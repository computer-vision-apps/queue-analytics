"""Published measurements and append-only annotation revisions for real and synthetic clips."""

import json
import re
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Header, Query, Response
from fastapi import Path as ApiPath
from fastapi.responses import FileResponse
from pydantic import Field

from queue_analytics.api.errors import ApiError
from queue_analytics.api.present import stamp
from queue_analytics.api.session import Owner
from queue_analytics.evaluation.blind_export import build_blind_template, build_run_blind_template
from queue_analytics.service.config import Annotation, Payload, QueueConfig, ResourceId
from queue_analytics.service.runner import Runners
from queue_analytics.store.repo import found

_MAX_JSON = 1_000_000
_MAX_ANNOTATIONS = 500
_MAX_LENGTH_ANNOTATIONS = 10_800  # 3 hours at 1 per second
_FAILURE_IMAGE_RE = re.compile(r"^[a-z0-9_]+\.jpg$")


class GroundTruthLength(Payload):
    """Human-observed queue length at a specific second of the clip."""

    second: int = Field(ge=0, le=10800, description="Clip time in whole seconds")
    length: int = Field(ge=0, le=500, description="Observed number of people in the queue")
    annotator: str = Field(default="local operator", min_length=1, max_length=80)


def _read(path: Path) -> Any:
    if not path.is_file():
        raise ApiError(404, "evaluation_unavailable", "evaluation artifact has not been generated")
    try:
        with path.open("rb") as stream:
            data = stream.read(_MAX_JSON + 1)
        if len(data) > _MAX_JSON:
            raise ValueError("evaluation artifact exceeds byte limit")
        return json.loads(data)
    except (ValueError, OSError) as error:
        raise ApiError(500, "evaluation_invalid", "evaluation artifact could not be read") from error


def _row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "version": row["version"],
        "mediaSeconds": row["seconds"],
        "outcome": row["outcome"],
        "reason": row["reason"],
        "actor": row["actor"],
        "createdAt": stamp(row["created"]),
    }


def _annotation_context(workers: Runners, run: str, payload: Annotation, owner: str) -> None:
    record = workers.repo.run(run, owner=owner)
    if record["status"] == "RUNNING":
        raise ApiError(409, "conflict", "wait until the run stops")
    config = QueueConfig.model_validate_json(record["config"])
    clip = workers.resolve_clip(config.sourceId, owner=owner)
    if payload.mediaSeconds >= clip.duration_seconds:
        raise ApiError(422, "validation_failed", "annotation lies outside the clip")


def _load_results_payload(path: Path) -> Any:
    baseline = _read(path)
    for folder in ("sealed", "model-comparison"):
        artifact = path.parent / folder / "results.json"
        if artifact.is_file():
            rows = _read(artifact)["scenes"]
            baseline["scenes"].extend(
                row for row in rows if folder == "sealed" or row["experiment"].endswith("stride 4")
            )
    real_path = path.parent / "real-results.json"
    if real_path.is_file():
        baseline["realEvaluation"] = _read(real_path)
    return baseline


def _build_blind_payload(
    workers: Runners, split: str | None, run_id: ResourceId | None, owner: str
) -> dict[str, Any]:
    if run_id is not None:
        record = workers.repo.run(run_id, owner=owner)
        config = QueueConfig.model_validate_json(record["config"])
        return build_run_blind_template(workers.resolve_clip(config.sourceId, owner=owner), config)
    truth_path = workers.settings.real_truth_path or (workers.settings.results_path.parent.parent / "real_truth.json")
    return build_blind_template(_read(truth_path), split=split)


def evaluation_routes(workers: Runners) -> APIRouter:
    router = APIRouter()
    router.include_router(_annotation_routes(workers))
    router.include_router(_ground_truth_routes(workers))

    @router.get("/evaluation/results")
    def results() -> Any:
        return _load_results_payload(workers.settings.results_path)

    @router.get("/evaluation/blind-export")
    def blind_export(
        owner: Owner,
        split: Annotated[str | None, Query(pattern=r"^(train|test)$")] = None,
        run_id: ResourceId | None = None,
    ) -> Response:
        payload = _build_blind_payload(workers, split, run_id, owner)
        return Response(
            json.dumps(payload, indent=2) + "\n",
            media_type="application/json",
            headers={
                "Content-Disposition": 'attachment; filename="blind-annotation-template.json"',
                "Cache-Control": "no-store",
            },
        )

    @router.get("/evaluation/failures/{filename}")
    def failure_image(filename: str) -> FileResponse:
        if not _FAILURE_IMAGE_RE.fullmatch(filename):
            raise ApiError(422, "validation_failed", "invalid failure image filename")
        root = workers.settings.failures_dir.resolve()
        target = (root / filename).resolve()
        if target.parent != root or not target.is_file():
            raise ApiError(404, "not_found", "failure image does not exist")
        return FileResponse(target, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @router.get("/queue-runs/{run}/evaluation")
    def comparison(run: ResourceId, owner: Owner) -> Any:
        record = workers.repo.run(run, owner=owner)
        config = QueueConfig.model_validate_json(record["config"])
        clip = workers.catalog.get(config.sourceId)
        if record["clip_hash"] != clip.sha256:
            raise ApiError(409, "sample_modified", "sample no longer matches the run")
        data = _read(clip.truth_path)
        return {
            "fps": data["fps"],
            "events": [
                {"mediaSeconds": x["frame"] / data["fps"], "outcome": x["outcome"], "dwellSeconds": x["dwell"]}
                for x in data["events"]
            ],
        }

    return router


def _ground_truth_routes(workers: Runners) -> APIRouter:
    """Per-second queue-length ground truth for real clips — used by the evaluation page."""
    router = APIRouter()
    database = workers.repo.db

    @router.get("/queue-runs/{run}/ground-truth")
    def list_lengths(run: ResourceId, owner: Owner) -> list[dict[str, Any]]:
        workers.repo.run(run, owner=owner)
        with database.connect() as db:
            rows = db.execute(
                "SELECT second, length, annotator, created FROM ground_truth_lengths "
                "WHERE run_id=? ORDER BY second LIMIT ?",
                (run, _MAX_LENGTH_ANNOTATIONS),
            ).fetchall()
        return [
            {
                "second": r["second"],
                "length": r["length"],
                "annotator": r["annotator"],
                "createdAt": stamp(r["created"]),
            }
            for r in rows
        ]

    @router.put("/queue-runs/{run}/ground-truth/{second}", status_code=201)
    def set_length(
        run: ResourceId,
        second: Annotated[int, ApiPath(ge=0, le=10800)],
        payload: GroundTruthLength,
        *,
        response: Response,
        owner: Owner,
    ) -> dict[str, Any]:
        if second != payload.second:
            raise ApiError(422, "validation_failed", "path second must match body second")
        record = workers.repo.run(run, owner=owner)
        if record["status"] == "RUNNING":
            raise ApiError(409, "conflict", "wait until the run stops")
        with database.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT 1 FROM ground_truth_lengths WHERE run_id=? AND second=?",
                (run, payload.second),
            ).fetchone()
            count = db.execute("SELECT count(*) FROM ground_truth_lengths WHERE run_id=?", (run,)).fetchone()[0]
            if existing is None and count >= _MAX_LENGTH_ANNOTATIONS:
                raise ApiError(429, "limit_reached", "ground-truth annotation capacity reached")
            db.execute(
                """INSERT INTO ground_truth_lengths(id, run_id, second, length, annotator, created)
                VALUES(?,?,?,?,?,?)
                ON CONFLICT(run_id, second) DO UPDATE SET
                length=excluded.length, annotator=excluded.annotator, created=excluded.created""",
                (uuid.uuid4().hex, run, payload.second, payload.length, payload.annotator, time.time()),
            )
            row = db.execute(
                "SELECT second, length, annotator, created FROM ground_truth_lengths WHERE run_id=? AND second=?",
                (run, payload.second),
            ).fetchone()
        response.status_code = 200 if existing is not None else 201
        return {
            "second": row["second"],
            "length": row["length"],
            "annotator": row["annotator"],
            "createdAt": stamp(row["created"]),
        }

    @router.delete("/queue-runs/{run}/ground-truth/{second}", status_code=204)
    def delete_length(
        run: ResourceId, second: Annotated[int, ApiPath(ge=0, le=10800)], owner: Owner
    ) -> Response:
        record = workers.repo.run(run, owner=owner)
        if record["status"] == "RUNNING":
            raise ApiError(409, "conflict", "wait until the run stops")
        with database.connect() as db:
            db.execute("DELETE FROM ground_truth_lengths WHERE run_id=? AND second=?", (run, second))
        return Response(status_code=204)

    return router


def _annotation_routes(workers: Runners) -> APIRouter:
    router = APIRouter()
    database = workers.repo.db

    @router.get("/queue-runs/{run}/annotations")
    def annotations(run: ResourceId, owner: Owner) -> list[dict[str, Any]]:
        workers.repo.run(run, owner=owner)
        with database.connect() as db:
            return [
                _row(row)
                for row in db.execute(
                    "SELECT * FROM evaluation_annotations WHERE run_id=? ORDER BY created,id,version LIMIT ?",
                    (run, _MAX_ANNOTATIONS),
                )
            ]

    def record(run: str, item: str, payload: Annotation, *, prior: str | None, owner: str) -> sqlite3.Row:
        _annotation_context(workers, run, payload, owner)
        with database.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute("SELECT count(*) FROM evaluation_annotations WHERE run_id=?", (run,)).fetchone()[0]
            if count >= _MAX_ANNOTATIONS:
                raise ApiError(429, "limit_reached", "annotation history capacity reached")
            version = 1
            if prior is not None:
                last = found(
                    db.execute(
                        "SELECT version FROM evaluation_annotations WHERE run_id=? AND id=? "
                        "ORDER BY version DESC LIMIT 1",
                        (run, item),
                    ).fetchone()
                )["version"]
                if prior != f'"{last}"':
                    raise ApiError(412, "version_conflict", "annotation changed")
                version = last + 1
            db.execute(
                """INSERT INTO evaluation_annotations(id,run_id,version,seconds,outcome,reason,actor,created)
                VALUES(?,?,?,?,?,?,?,?)""",
                (item, run, version, payload.mediaSeconds, payload.outcome, payload.reason, payload.actor, time.time()),
            )
            return found(
                db.execute("SELECT * FROM evaluation_annotations WHERE id=? AND version=?", (item, version)).fetchone()
            )

    @router.post("/queue-runs/{run}/annotations", status_code=201)
    def annotate(run: ResourceId, payload: Annotation, response: Response, owner: Owner) -> dict[str, Any]:
        row = record(run, uuid.uuid4().hex, payload, prior=None, owner=owner)
        response.headers["ETag"] = '"1"'
        return _row(row)

    @router.patch("/queue-runs/{run}/annotations/{item}")
    def revise(
        run: ResourceId,
        item: ResourceId,
        payload: Annotation,
        response: Response,
        *,
        owner: Owner,
        if_match: Annotated[str | None, Header()] = None,
    ) -> dict[str, Any]:
        if if_match is None:
            raise ApiError(428, "precondition_required", "If-Match is required")
        row = record(run, item, payload, prior=if_match, owner=owner)
        response.headers["ETag"] = f'"{row["version"]}"'
        return _row(row)

    return router
