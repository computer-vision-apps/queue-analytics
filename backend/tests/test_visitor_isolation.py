"""Two public-demo visitors on one server: each uses their own work, and neither can see or change the other's."""

from __future__ import annotations

import sqlite3
import tempfile
import threading
import time
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from importlib import resources
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_http_workflow import QUEUE, ROOT, URL

from queue_analytics.api.app import create_app
from queue_analytics.catalog import Catalog, CatalogError
from queue_analytics.service.config import QueueConfig
from queue_analytics.service.demo_limits import DemoLimiter
from queue_analytics.service.runner import Runners
from queue_analytics.service.visitors import Visitors
from queue_analytics.settings import Settings
from queue_analytics.store.db import Database
from queue_analytics.store.repo import Repository
from queue_analytics.store.visitors import VisitorStore
from queue_analytics.vision.uploads import UploadCapacityError, UploadStore

BASE = "http://127.0.0.1:8020"
COOKIE = "qa_visitor"
PUBLIC = {
    f"{URL}/meta",
    f"{URL}/session",
    f"{URL}/evaluation/results",
    f"{URL}/evaluation/failures/{{filename}}",
}


def tiny_clip(frames: int = 8) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "clip.mp4"
        writer = cv2.VideoWriter(str(target), cv2.VideoWriter.fourcc(*"mp4v"), 8.0, (128, 96))
        for index in range(frames):
            writer.write(np.full((96, 128, 3), 80 + index * 2, dtype=np.uint8))
        writer.release()
        return target.read_bytes()


def demo_settings(data: Path, **extra: str) -> Settings:
    env = {
        "QUEUE_ANALYTICS_MODE": "demo",
        "QUEUE_ANALYTICS_DATA_DIR": str(data),
        "QUEUE_ANALYTICS_DEMO_UPLOADS": "1",
        "QUEUE_ANALYTICS_DEMO_RATE_LIMIT_REQUESTS": "1000",
        "QUEUE_ANALYTICS_MODEL_PATH": str(data / "missing.onnx"),
        **extra,
    }
    return Settings.from_env(env, root=ROOT)


@contextmanager
def serving(settings: Settings) -> Generator[FastAPI]:
    app = create_app(settings)
    with TestClient(app, base_url=BASE):
        yield app


def visitor(app: FastAPI) -> TestClient:
    """A separate browser profile: its own cookie jar, bootstrapped by the server."""
    client = TestClient(app, base_url=BASE)
    response = client.post(f"{URL}/session")
    assert response.status_code == 200, response.text
    return client


def wait_done(client: TestClient, run: str) -> str:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        status = client.get(f"{URL}/queue-runs/{run}").json()["status"]
        if status != "RUNNING":
            return str(status)
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def upload(client: TestClient) -> str:
    response = client.post(f"{URL}/uploads", content=tiny_clip(), headers={"Content-Type": "video/mp4"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def own_work(client: TestClient) -> dict[str, str]:
    """One upload, queue, completed run, annotation and per-second count belonging to this visitor."""
    clip = upload(client)
    queue = client.post(f"{URL}/queues", json={**QUEUE, "sourceId": clip, "name": "Visitor lane"})
    assert queue.status_code == 201, queue.text
    run = client.post(f"{URL}/queue-runs", json={"queueId": queue.json()["id"], "clipId": clip, "speed": 32})
    assert run.status_code == 202, run.text
    assert wait_done(client, run.json()["id"]) == "COMPLETED"
    path = f"{URL}/queue-runs/{run.json()['id']}"
    note = client.post(f"{path}/annotations", json={"mediaSeconds": 0.5, "outcome": "LOST", "reason": "seen"})
    assert note.status_code == 201, note.text
    assert client.put(f"{path}/ground-truth/0", json={"second": 0, "length": 1}).status_code == 201
    return {"clip": clip, "queue": queue.json()["id"], "run": run.json()["id"], "item": note.json()["id"]}


def snapshot(client: TestClient, own: dict[str, str]) -> dict[str, Any]:
    path = f"{URL}/queue-runs/{own['run']}"
    frame = client.get(f"{URL}/catalog/{own['clip']}/frame.jpg")
    ranged = client.get(f"{URL}/catalog/{own['clip']}/video", headers={"Range": "bytes=0-31"})
    assert frame.status_code == 200
    assert ranged.status_code == 206
    return {
        "queue": client.get(f"{URL}/queues/{own['queue']}").json(),
        "run": client.get(path).json(),
        "annotations": client.get(f"{path}/annotations").json(),
        "truth": client.get(f"{path}/ground-truth").json(),
        "overlay": client.get(f"{path}/overlay").status_code,
        "video": ranged.content,
    }


def foreign_requests(own: dict[str, str]) -> list[tuple[str, str, dict[str, Any]]]:
    path = f"{URL}/queue-runs/{own['run']}"
    queue = f"{URL}/queues/{own['queue']}"
    clip = f"{URL}/catalog/{own['clip']}"
    note = {"mediaSeconds": 0.5, "outcome": "LOST", "reason": "not mine"}
    config = {**QUEUE, "sourceId": own["clip"]}
    reads = [
        clip + "/frame.jpg",
        clip + "/video",
        clip + "/video?playback=1",
        queue,
        path,
        *(f"{path}/{name}" for name in ("summary", "stream", "overlay", "timeline", "events", "export.csv")),
        *(f"{path}/{name}" for name in ("preview.jpg", "evaluation", "annotations", "ground-truth")),
        f"{URL}/evaluation/blind-export?run_id={own['run']}",
    ]
    calls: list[tuple[str, str, dict[str, Any]]] = [("GET", url, {}) for url in reads]
    calls += [
        ("GET", clip + "/video", {"headers": {"Range": "bytes=0-31"}}),
        ("PATCH", queue, {"json": {**QUEUE, "name": "taken"}, "headers": {"If-Match": '"1"'}}),
        ("DELETE", queue, {}),
        ("POST", f"{URL}/queues", {"json": config}),
        ("POST", f"{URL}/queue-runs", {"json": {"queueId": own["queue"], "clipId": own["clip"], "speed": 32}}),
        ("POST", path + "/stop", {}),
        ("POST", path + "/resume", {}),
        ("POST", path + "/annotations", {"json": note}),
        ("PATCH", f"{path}/annotations/{own['item']}", {"json": note, "headers": {"If-Match": '"1"'}}),
        ("PUT", path + "/ground-truth/0", {"json": {"second": 0, "length": 9}}),
        ("DELETE", path + "/ground-truth/0", {}),
        ("DELETE", path, {}),
        ("DELETE", f"{URL}/uploads/{own['clip']}", {}),
    ]
    return calls


def assert_denied(client: TestClient, calls: list[tuple[str, str, dict[str, Any]]]) -> None:
    for method, url, options in calls:
        response = client.request(method, url, **options)
        # An identifier owned by someone else must look exactly like one that does not exist.
        assert response.status_code in {404, 422}, f"{method} {url} -> {response.status_code} {response.text[:200]}"
        assert response.json()["error"]["code"] in {"not_found", "unknown_sample"}, f"{method} {url}"


# Scenario [SEC-04] (docs/testing.md)
def test_two_visitors_keep_their_own_work_and_cannot_touch_the_others(tmp_path: Path) -> None:
    with serving(demo_settings(tmp_path)) as app:
        first, second = visitor(app), visitor(app)
        assert first.cookies[COOKIE] != second.cookies[COOKIE]
        mine = own_work(first)
        before = snapshot(first, mine)

        catalog = [clip["id"] for clip in second.get(f"{URL}/catalog").json()]
        assert "orderly" in catalog
        assert mine["clip"] not in catalog
        assert second.get(f"{URL}/queues").json() == []
        assert second.get(f"{URL}/queue-runs").json() == []
        assert_denied(second, foreign_requests(mine))

        theirs = own_work(second)
        assert_denied(first, foreign_requests(theirs))
        assert snapshot(first, mine) == before
        assert [row["id"] for row in first.get(f"{URL}/queues").json()] == [mine["queue"]]
        assert [row["id"] for row in first.get(f"{URL}/queue-runs").json()] == [mine["run"]]

        assert second.delete(f"{URL}/queue-runs/{theirs['run']}").status_code == 204
        assert second.delete(f"{URL}/queues/{theirs['queue']}").status_code == 204
        assert snapshot(first, mine) == before


def operations(app: FastAPI) -> Generator[tuple[str, str]]:
    ids = {"sample": "orderly", "queue": "a" * 32, "run": "b" * 32, "item": "c" * 32, "second": "0"}
    for path, methods in app.openapi()["paths"].items():
        if path.startswith("/api/") and path not in PUBLIC:
            for method in methods:
                yield method.upper(), path.format(**ids)


def test_every_visitor_route_refuses_a_missing_or_forged_session(tmp_path: Path) -> None:
    with serving(demo_settings(tmp_path)) as app:
        anonymous = TestClient(app, base_url=BASE)
        forged = TestClient(app, base_url=BASE)
        forged.cookies.set(COOKIE, "f" * 43)
        checked = 0
        for method, url in operations(app):
            kind = "video/mp4" if url.endswith("/uploads") else "application/json"
            for client, code in ((anonymous, "session_required"), (forged, "session_expired")):
                response = client.request(method, url, content=b"{}", headers={"Content-Type": kind})
                assert response.status_code == 401, f"{method} {url} -> {response.status_code} {response.text[:200]}"
                assert response.json()["error"]["code"] == code
            checked += 1
        assert checked >= 28
        assert anonymous.get(f"{URL}/meta").status_code == 200
        assert not list(tmp_path.glob("uploads/*"))


def test_session_cookie_is_server_issued_private_and_stable_across_tabs(tmp_path: Path) -> None:
    with serving(demo_settings(tmp_path)) as app:
        tab = TestClient(app, base_url=BASE)
        first = tab.post(f"{URL}/session")
        cookie = first.headers["set-cookie"].lower()
        assert "httponly" in cookie
        assert "samesite=strict" in cookie
        assert "secure" not in cookie
        assert tab.cookies[COOKIE] not in first.text
        # A second tab of the same profile sends the cookie and stays the same visitor.
        again = tab.post(f"{URL}/session")
        assert again.json()["visitorId"] == first.json()["visitorId"]
        token = tab.cookies[COOKIE]
        with closing(sqlite3.connect(tmp_path / "queue-analytics.db")) as db:
            stored = [str(value) for row in db.execute("SELECT * FROM visitor_sessions") for value in row]
        assert token not in stored

        duplicated = TestClient(app, base_url=BASE)
        header = {"Cookie": f"{COOKIE}={token}; {COOKIE}={token}"}
        assert duplicated.get(f"{URL}/queues", headers=header).status_code == 401

        secure = TestClient(app, base_url="https://demo.example.com")
        assert "secure" in secure.post(f"{URL}/session").headers["set-cookie"].lower()


def test_overlapping_tab_requests_keep_the_newest_session_expiry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = Database(tmp_path / "visitor.db")
    database.migrate()
    visitors = Visitors(VisitorStore(database), idle_seconds=20, limit=5)
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now)
    original = visitors.start()
    assert original is not None

    first_query_done, release_first = threading.Event(), threading.Event()
    connect = database.connect

    @contextmanager
    def overlap() -> Generator[sqlite3.Connection]:
        with connect() as db:
            yield db
        if threading.current_thread() is not threading.main_thread() and not first_query_done.is_set():
            first_query_done.set()
            assert release_first.wait(5)

    monkeypatch.setattr(database, "connect", overlap)
    now += 5
    with ThreadPoolExecutor(max_workers=1) as pool:
        older_tab = pool.submit(visitors.resume, original.token)
        try:
            assert first_query_done.wait(5)
            now += 5
            newer_tab = visitors.resume(original.token)
            assert newer_tab is not None
            assert newer_tab.owner == original.owner
        finally:
            release_first.set()
        assert older_tab.result(timeout=5) is not None

    now += 16
    assert visitors.live(original.owner), "the session must survive until the newer tab's expiry"
    now += 4
    assert visitors.resume(original.token) is None


def test_local_mode_needs_no_session(tmp_path: Path) -> None:
    settings = Settings.from_env({"QUEUE_ANALYTICS_DATA_DIR": str(tmp_path)}, root=ROOT)
    with TestClient(create_app(settings), base_url=BASE) as client:
        body = client.post(f"{URL}/session")
        assert body.json() == {"visitorId": None, "expiresAt": None}
        assert "set-cookie" not in body.headers
        assert client.get(f"{URL}/queues").status_code == 200
        assert client.get(f"{URL}/meta").json()["uploadsEnabled"] is True


def expire(data: Path, client: TestClient) -> None:
    identity = client.post(f"{URL}/session").json()["visitorId"]
    with closing(sqlite3.connect(data / "queue-analytics.db")) as db:
        db.execute("UPDATE visitor_sessions SET expires=? WHERE owner=?", (time.time() - 1, identity))
        db.commit()


def counts(data: Path) -> dict[str, int]:
    tables = ("queue_configs", "queue_runs", "queue_transitions", "evaluation_annotations", "ground_truth_lengths")
    with closing(sqlite3.connect(data / "queue-analytics.db")) as db:
        return {name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0] for name in tables}


# Scenario [SEC-05] (docs/testing.md)
def test_expired_session_loses_access_and_its_data_is_removed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(DemoLimiter, "should_purge", lambda _self, interval_seconds=15.0: True)
    with serving(demo_settings(tmp_path)) as app:
        leaving, staying = visitor(app), visitor(app)
        gone = own_work(leaving)
        kept = own_work(staying)
        before = snapshot(staying, kept)
        expire(tmp_path, leaving)

        response = leaving.get(f"{URL}/queue-runs/{gone['run']}")  # a saved link
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "session_expired"

        fresh = leaving.post(f"{URL}/session")
        assert fresh.status_code == 200
        assert leaving.get(f"{URL}/queues").json() == []
        assert_denied(leaving, foreign_requests(gone))
        assert snapshot(staying, kept) == before
        assert [path.stem for path in (tmp_path / "uploads").glob("*")] == [kept["clip"]]
        assert counts(tmp_path)["queue_configs"] == 1
        assert counts(tmp_path)["queue_runs"] == 1


def test_expiry_stops_an_active_run_and_ends_its_live_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(DemoLimiter, "should_purge", lambda _self, interval_seconds=15.0: True)
    with serving(demo_settings(tmp_path)) as app:
        owner, other = visitor(app), visitor(app)
        queue = owner.post(f"{URL}/queues", json=QUEUE).json()["id"]
        run = owner.post(f"{URL}/queue-runs", json={"queueId": queue, "clipId": "orderly", "speed": 1}).json()["id"]
        timer = threading.Timer(1.0, expire, args=(tmp_path, owner))
        timer.start()
        started = time.monotonic()
        stream = owner.get(f"{URL}/queue-runs/{run}/stream")
        timer.join()
        assert stream.status_code == 200
        assert time.monotonic() - started < 8, "the stream must end once its session has expired"

        assert other.get(f"{URL}/queues").status_code == 200  # any request performs the cleanup
        assert counts(tmp_path)["queue_runs"] == 0
        assert counts(tmp_path)["queue_configs"] == 0


def test_abandoned_data_is_removed_without_any_further_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("queue_analytics.service.runner._SWEEP_SECONDS", 0.1)
    with serving(demo_settings(tmp_path)) as app:
        leaving = visitor(app)
        own_work(leaving)
        expire(tmp_path, leaving)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and (counts(tmp_path)["queue_configs"] or list(tmp_path.glob("uploads/*"))):
            time.sleep(0.05)
        assert counts(tmp_path) == dict.fromkeys(counts(tmp_path), 0)
        assert list(tmp_path.glob("uploads/*")) == []


def test_restart_keeps_ownership(tmp_path: Path) -> None:
    with serving(demo_settings(tmp_path)) as app:
        owner = visitor(app)
        mine = own_work(owner)
        token = owner.cookies[COOKIE]
    with serving(demo_settings(tmp_path)) as app:
        returning = TestClient(app, base_url=BASE)
        returning.cookies.set(COOKIE, token)
        assert returning.get(f"{URL}/queue-runs/{mine['run']}").json()["status"] == "COMPLETED"
        assert visitor(app).get(f"{URL}/queue-runs/{mine['run']}").status_code == 404
        # Uploaded media never survives a restart.
        assert returning.get(f"{URL}/catalog/{mine['clip']}/frame.jpg").status_code == 422
        assert not list((tmp_path / "uploads").glob("*"))


def legacy_database(path: Path) -> None:
    """A database written before ownership existed: schema 2 with one finished run."""
    folder = resources.files("queue_analytics.store").joinpath("migrations")
    with closing(sqlite3.connect(path)) as db:
        for name in ("001_init.sql", "002_ground_truth_and_uploads.sql"):
            db.executescript(folder.joinpath(name).read_text(encoding="utf-8"))
        config = '{"sourceId":"orderly","name":"Legacy lane","timezone":"UTC","detector":"frozen"}'
        ended = time.time() - 7200
        db.execute("INSERT INTO queue_configs VALUES(?,1,?)", ("1" * 32, config))
        db.execute(
            "INSERT INTO queue_runs(id,queue_id,config_version,config,clip_hash,status,speed,created,ended) "
            "VALUES(?,?,1,?,'hash','COMPLETED',4,?,?)",
            ("2" * 32, "1" * 32, config, ended - 10, ended),
        )
        db.execute("PRAGMA user_version = 2")
        db.commit()


def test_records_without_an_owner_stay_local_and_are_never_shown_or_purged_by_the_demo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(DemoLimiter, "should_purge", lambda _self, interval_seconds=15.0: True)
    legacy_database(tmp_path / "queue-analytics.db")
    with serving(demo_settings(tmp_path)) as app:
        stranger = visitor(app)
        assert stranger.get(f"{URL}/queues").json() == []
        assert stranger.get(f"{URL}/queue-runs").json() == []
        for url in (f"{URL}/queues/{'1' * 32}", f"{URL}/queue-runs/{'2' * 32}"):
            assert stranger.get(url).status_code == 404
            assert stranger.delete(url).status_code == 404
    local = Settings.from_env({"QUEUE_ANALYTICS_DATA_DIR": str(tmp_path)}, root=ROOT)
    with TestClient(create_app(local), base_url=BASE) as operator:
        assert [row["id"] for row in operator.get(f"{URL}/queues").json()] == ["1" * 32]
        assert [row["id"] for row in operator.get(f"{URL}/queue-runs").json()] == ["2" * 32]


def test_local_operator_does_not_inherit_visitor_records(tmp_path: Path) -> None:
    with serving(demo_settings(tmp_path)) as app:
        mine = own_work(visitor(app))
    local = Settings.from_env({"QUEUE_ANALYTICS_DATA_DIR": str(tmp_path)}, root=ROOT)
    with TestClient(create_app(local), base_url=BASE) as operator:
        assert operator.get(f"{URL}/queues").json() == []
        assert operator.get(f"{URL}/queue-runs/{mine['run']}").status_code == 404


def test_one_visitor_cannot_push_out_anothers_upload(tmp_path: Path) -> None:
    with serving(demo_settings(tmp_path)) as app:
        quiet, busy = visitor(app), visitor(app)
        kept = upload(quiet)
        latest = [upload(busy) for _ in range(17)][-1]
        assert quiet.get(f"{URL}/catalog/{kept}/frame.jpg").status_code == 200
        assert busy.get(f"{URL}/catalog/{latest}/frame.jpg").status_code == 200


def test_one_visitor_cannot_fill_the_shared_queue_capacity(tmp_path: Path) -> None:
    with serving(demo_settings(tmp_path, QUEUE_ANALYTICS_MAX_SOURCES="40")) as app:
        hungry, other = visitor(app), visitor(app)
        codes = [hungry.post(f"{URL}/queues", json=QUEUE).status_code for _ in range(41)]
        assert 429 in codes
        assert other.post(f"{URL}/queues", json=QUEUE).status_code == 201


# Scenario [SEC-06] (docs/testing.md)
def test_demo_uploads_stay_off_until_enabled(tmp_path: Path) -> None:
    settings = Settings.from_env(
        {"QUEUE_ANALYTICS_MODE": "demo", "QUEUE_ANALYTICS_DATA_DIR": str(tmp_path)}, root=ROOT
    )
    with serving(settings) as app:
        client = visitor(app)
        assert client.get(f"{URL}/meta").json()["uploadsEnabled"] is False
        response = client.post(f"{URL}/uploads", content=tiny_clip(), headers={"Content-Type": "video/mp4"})
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "uploads_disabled"
        assert not list(tmp_path.glob("uploads/*"))


def test_new_session_creation_is_bounded_without_evicting_live_visitors(tmp_path: Path) -> None:
    with serving(demo_settings(tmp_path, QUEUE_ANALYTICS_DEMO_MAX_VISITORS="2")) as app:
        first, second = visitor(app), visitor(app)
        third = TestClient(app, base_url=BASE).post(f"{URL}/session")
        assert third.status_code == 429
        assert int(third.headers["retry-after"]) >= 1
        assert first.post(f"{URL}/session").status_code == 200
        assert second.get(f"{URL}/queues").status_code == 200


def test_new_sessions_from_one_peer_are_rate_limited(tmp_path: Path) -> None:
    with serving(demo_settings(tmp_path, QUEUE_ANALYTICS_DEMO_NEW_VISITORS_PER_WINDOW="1")) as app:
        first = visitor(app)
        refused = TestClient(app, base_url=BASE).post(f"{URL}/session")
        assert refused.status_code == 429
        assert int(refused.headers["retry-after"]) >= 1
        assert first.post(f"{URL}/session").status_code == 200  # an existing session is not a new one


def test_a_full_upload_store_refuses_newcomers_instead_of_removing_other_peoples_clips(tmp_path: Path) -> None:
    limits = Settings.from_env({}, root=ROOT).video_limits
    store = UploadStore(tmp_path / "uploads", max_uploads=2, per_owner=1)

    def send(owner: str) -> str:
        staged = tmp_path / f"{owner}.mp4"
        staged.write_bytes(tiny_clip())
        return store.register(staged, ".mp4", "0" * 64, limits, owner=owner).sample_id

    first, second = send("a"), send("b")
    with pytest.raises(UploadCapacityError):
        send("c")
    assert {path.stem for path in (tmp_path / "uploads").iterdir()} == {first, second}
    replacement = send("a")  # an owner may always replace their own
    assert {path.stem for path in (tmp_path / "uploads").iterdir()} == {replacement, second}
    assert store.delete(second, owner="a") is False
    with pytest.raises(CatalogError):
        store.get(second, owner="a")


def test_cached_overlays_of_one_visitor_never_displace_anothers(tmp_path: Path) -> None:
    database = Database(tmp_path / "cache.db")
    database.migrate()
    workers = Runners(Repository(database), Catalog.load(ROOT / "samples"), demo_settings(tmp_path))
    clip = workers.resolve_clip("orderly", owner="")
    config = QueueConfig.model_validate({**QUEUE, "sourceId": "orderly"})
    for run, owner in [("quiet", "a"), *((f"busy{number}", "b") for number in range(20))]:
        workers._owners[run] = owner
        workers._init_overlay(run, config, clip)
    assert workers.overlay("quiet") is not None
    assert workers.overlay("busy19") is not None
    assert workers.overlay("busy0") is None


def test_a_failed_cleanup_sweep_is_logged_and_tried_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    attempts = threading.Event()
    calls: list[int] = []

    def failing(_self: Runners, *, force: bool = False) -> None:
        calls.append(1)
        if len(calls) > 2:
            attempts.set()
        if len(calls) > 1:  # the first call is the one made at start-up
            raise OSError("disk gone")

    monkeypatch.setattr("queue_analytics.service.runner._SWEEP_SECONDS", 0.05)
    monkeypatch.setattr(Runners, "purge", failing)
    with serving(demo_settings(tmp_path)):
        assert attempts.wait(5), "the sweep must survive an error"
