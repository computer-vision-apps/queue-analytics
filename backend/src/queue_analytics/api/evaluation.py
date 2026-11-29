"""Published synthetic measurements and append-only local annotation revisions."""

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Header, Response

from queue_analytics.api.errors import ApiError
from queue_analytics.api.present import stamp
from queue_analytics.service.config import Annotation, QueueConfig, ResourceId
from queue_analytics.service.runner import Runners
from queue_analytics.store.repo import found

_MAX_JSON = 1_000_000
_MAX_ANNOTATIONS = 500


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


def _annotation_context(workers: Runners, run: str, payload: Annotation) -> None:
    record = workers.repo.run(run)
    if record["status"] == "RUNNING":
        raise ApiError(409, "conflict", "wait until the run stops")
    config = QueueConfig.model_validate_json(record["config"])
    clip = workers.catalog.get(config.sourceId)
    if payload.mediaSeconds >= clip.duration_seconds:
        raise ApiError(422, "validation_failed", "annotation lies outside the clip")


def evaluation_routes(workers: Runners) -> APIRouter:
    router = APIRouter()
    router.include_router(_annotation_routes(workers))

    @router.get("/evaluation/results")
    def results() -> Any:
        path = workers.settings.results_path
        baseline = _read(path)
        for folder in ("sealed", "model-comparison"):
            artifact = path.parent / folder / "results.json"
            if artifact.is_file():
                rows = _read(artifact)["scenes"]
                baseline["scenes"].extend(
                    row for row in rows if folder == "sealed" or row["experiment"].endswith("stride 4")
                )
        return baseline

    @router.get("/queue-runs/{run}/evaluation")
    def comparison(run: ResourceId) -> Any:
        record = workers.repo.run(run)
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


def _annotation_routes(workers: Runners) -> APIRouter:
    router = APIRouter()
    database = workers.repo.db

    @router.get("/queue-runs/{run}/annotations")
    def annotations(run: ResourceId) -> list[dict[str, Any]]:
        workers.repo.run(run)
        with database.connect() as db:
            return [
                _row(row)
                for row in db.execute(
                    "SELECT * FROM evaluation_annotations WHERE run_id=? ORDER BY created,id,version LIMIT ?",
                    (run, _MAX_ANNOTATIONS),
                )
            ]

    def record(run: str, item: str, payload: Annotation, prior: str | None) -> sqlite3.Row:
        _annotation_context(workers, run, payload)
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
                """INSERT INTO evaluation_annotations(id,run_id,version,seconds,outcome,reason,created)
                VALUES(?,?,?,?,?,?,?)""",
                (item, run, version, payload.mediaSeconds, payload.outcome, payload.reason, time.time()),
            )
            return found(
                db.execute("SELECT * FROM evaluation_annotations WHERE id=? AND version=?", (item, version)).fetchone()
            )

    @router.post("/queue-runs/{run}/annotations", status_code=201)
    def annotate(run: ResourceId, payload: Annotation, response: Response) -> dict[str, Any]:
        row = record(run, uuid.uuid4().hex, payload, None)
        response.headers["ETag"] = '"1"'
        return _row(row)

    @router.patch("/queue-runs/{run}/annotations/{item}")
    def revise(
        run: ResourceId,
        item: ResourceId,
        payload: Annotation,
        response: Response,
        *,
        if_match: Annotated[str | None, Header()] = None,
    ) -> dict[str, Any]:
        if if_match is None:
            raise ApiError(428, "precondition_required", "If-Match is required")
        row = record(run, item, payload, if_match)
        response.headers["ETag"] = f'"{row["version"]}"'
        return _row(row)

    return router
