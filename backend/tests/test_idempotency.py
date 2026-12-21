"""A create whose reply was lost can be sent again without creating a second queue or run."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from test_http_workflow import QUEUE, ROOT, URL
from test_visitor_isolation import BASE, demo_settings, serving, visitor, wait_done

from queue_analytics.api.app import create_app
from queue_analytics.settings import Settings

KEY = "Idempotency-Key"
REPLAYED = "idempotency-replayed"


def local(data: Path, **extra: str) -> Settings:
    return Settings.from_env({"QUEUE_ANALYTICS_DATA_DIR": str(data), **extra}, root=ROOT)


def start(client: TestClient, queue: str, key: str | None, *, speed: int = 32) -> Any:
    body = {"queueId": queue, "clipId": "orderly", "speed": speed}
    return client.post(f"{URL}/queue-runs", json=body, headers={KEY: key} if key else {})


def make(client: TestClient, key: str | None, **changes: str) -> Any:
    return client.post(f"{URL}/queues", json={**QUEUE, **changes}, headers={KEY: key} if key else {})


def ids(client: TestClient, path: str) -> list[str]:
    return [row["id"] for row in client.get(f"{URL}/{path}").json()]


# Scenario [REL-05] (docs/testing.md)
def test_repeating_a_create_returns_the_first_result_and_new_intents_stay_new(tmp_path: Path) -> None:
    with TestClient(create_app(local(tmp_path)), base_url=BASE) as client:
        first = make(client, "intent-0001:queue")
        again = make(client, "intent-0001:queue")
        assert (first.status_code, again.status_code) == (201, 201)
        assert again.json() == first.json()
        assert REPLAYED not in first.headers
        assert again.headers[REPLAYED] == "true"
        queue = first.json()["id"]

        run = start(client, queue, "intent-0001:run")
        repeat = start(client, queue, "intent-0001:run")
        assert (run.status_code, repeat.status_code) == (202, 202)
        assert repeat.json()["id"] == run.json()["id"]
        assert repeat.headers[REPLAYED] == "true"
        assert wait_done(client, run.json()["id"]) == "COMPLETED"

        intentional = start(client, queue, "intent-0002:run")
        unkeyed = start(client, queue, None)
        assert len({run.json()["id"], intentional.json()["id"], unkeyed.json()["id"]}) == 3
        assert len(ids(client, "queues")) == 1
        assert len(ids(client, "queue-runs")) == 3


def test_a_key_cannot_be_reused_for_a_different_request(tmp_path: Path) -> None:
    with TestClient(create_app(local(tmp_path)), base_url=BASE) as client:
        queue = make(client, "reused-key-1").json()["id"]
        changed = make(client, "reused-key-1", name="Another name")
        assert changed.status_code == 409
        assert changed.json()["error"]["code"] == "conflict"
        assert start(client, queue, "reused-key-2").status_code == 202
        assert start(client, queue, "reused-key-2", speed=4).status_code == 409
        assert len(ids(client, "queue-runs")) == 1


def test_malformed_keys_are_refused(tmp_path: Path) -> None:
    with TestClient(create_app(local(tmp_path)), base_url=BASE) as client:
        for key in ("short", "has spaces in it", "x" * 81):
            response = make(client, key)
            assert response.status_code == 400, key
            assert response.json()["error"]["code"] == "invalid_idempotency_key"
        assert ids(client, "queues") == []


def test_replay_is_answered_even_when_no_new_run_would_be_admitted(tmp_path: Path) -> None:
    settings = demo_settings(
        tmp_path,
        QUEUE_ANALYTICS_DEMO_RATE_LIMIT_REQUESTS="1",
        QUEUE_ANALYTICS_MAX_CONCURRENT_SESSIONS="1",
    )
    with serving(settings) as app:
        client = visitor(app)
        queue = make(client, "busy-server:queue").json()["id"]
        run = start(client, queue, "busy-server:run", speed=1)
        assert run.status_code == 202
        repeat = start(client, queue, "busy-server:run", speed=1)
        assert repeat.status_code == 202, repeat.text
        assert repeat.json()["id"] == run.json()["id"]
        assert start(client, queue, "busy-server:next", speed=1).status_code == 429


def test_keys_belong_to_one_visitor(tmp_path: Path) -> None:
    with serving(demo_settings(tmp_path)) as app:
        first, second = visitor(app), visitor(app)
        mine = make(first, "same-key-000")
        theirs = make(second, "same-key-000", name="Theirs")
        assert (mine.status_code, theirs.status_code) == (201, 201)
        assert mine.json()["id"] != theirs.json()["id"]
        assert REPLAYED not in theirs.headers


def test_replay_survives_a_restart_and_never_recreates_a_deleted_item(tmp_path: Path) -> None:
    with TestClient(create_app(local(tmp_path)), base_url=BASE) as client:
        queue = make(client, "restart:queue").json()["id"]
        run = start(client, queue, "restart:run").json()["id"]
        assert wait_done(client, run) == "COMPLETED"
    with TestClient(create_app(local(tmp_path)), base_url=BASE) as client:
        assert start(client, queue, "restart:run").json()["id"] == run
        assert client.delete(f"{URL}/queue-runs/{run}").status_code == 204
        assert start(client, queue, "restart:run").status_code == 404
        assert ids(client, "queue-runs") == []


def test_concurrent_tabs_sending_one_intent_create_one_run(tmp_path: Path) -> None:
    with TestClient(create_app(local(tmp_path)), base_url=BASE) as client:
        queue = make(client, "tabs:queue1").json()["id"]
        with ThreadPoolExecutor(max_workers=6) as tabs:
            replies = list(tabs.map(lambda _: start(client, queue, "tabs:run01", speed=1), range(6)))
        assert {reply.status_code for reply in replies} == {202}
        assert len({reply.json()["id"] for reply in replies}) == 1
        assert len(ids(client, "queue-runs")) == 1
