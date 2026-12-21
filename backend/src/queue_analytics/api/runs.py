"""Run commands, measured history, aggregate export and SSE."""

import asyncio
import csv
import io
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from queue_analytics.api.errors import ApiError
from queue_analytics.api.intent import IdempotencyKey, intent, mark_replay
from queue_analytics.api.present import run_item, summary
from queue_analytics.api.session import Owner
from queue_analytics.service.config import QueueConfig, ResourceId, StartRun
from queue_analytics.service.runner import Runners
from queue_analytics.store.read import ReadModel, RunView
from queue_analytics.store.repo import NotFoundError

MAX_MEDIA = 1800
_MAX_RANGE = 500
_MAX_STREAMS = 16
_MAX_PER_RUN = 4
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0, le=100_000)]


def _formula_safe(value: str) -> str:
    if value[:1] in {"\t", "\r", "\n"} or value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _export(name: str, reader: ReadModel, run: str) -> Response:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(
        (
            "queue",
            "clip_second",
            "estimated_queue_length",
            "detector_confidence",
            "estimated_joins",
            "estimated_reached_till",
            "estimated_side_exits",
            "estimated_lost",
        )
    )
    for row in reader.timeline(run, 0, MAX_MEDIA):
        writer.writerow(
            (
                _formula_safe(name),
                row["mediaSeconds"],
                row["observedQueueLength"],
                row["confidence"],
                row["joinCount"],
                row["reachedTill"],
                row["leftUnserved"],
                row["lost"],
            )
        )
    return Response(
        buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="queue-analytics.csv"'},
    )


def run_routes(workers: Runners, reader: ReadModel) -> APIRouter:
    router = APIRouter()
    router.include_router(_runs(workers), prefix="/queue-runs")
    router.include_router(_history(workers, reader), prefix="/queue-runs")
    router.include_router(_stream(workers, reader), prefix="/queue-runs")
    return router


def _runs(workers: Runners) -> APIRouter:
    router = APIRouter()
    repo = workers.repo

    @router.post("", status_code=202)
    def start(
        payload: StartRun, request: Request, response: Response, *, owner: Owner,
        idempotency_key: IdempotencyKey = None,
    ) -> dict[str, Any]:
        operation = intent(idempotency_key, payload.model_dump_json())
        if repo.replayed(owner, "run", operation) is None:  # sending an intent again costs no allowance
            workers.check_demo_rate(request.client.host if request.client is not None else "unknown")
        key, replayed = workers.start(payload, owner=owner, operation=operation)
        mark_replay(response, replayed)
        response.headers["Location"] = f"/api/v1/queue-runs/{key}"
        return run_item(repo.run(key, owner=owner))

    @router.get("")
    def runs(owner: Owner, limit: Limit = 50, offset: Offset = 0) -> list[dict[str, Any]]:
        return [run_item(row) for row in repo.list_runs(limit, offset, owner=owner)]

    @router.get("/{run}")
    def get(run: ResourceId, owner: Owner) -> dict[str, Any]:
        return run_item(repo.run(run, owner=owner))

    @router.post("/{run}/stop")
    def stop(run: ResourceId, owner: Owner) -> dict[str, Any]:
        workers.stop(run, owner=owner)
        return run_item(repo.run(run, owner=owner))

    @router.post("/{run}/resume", status_code=202)
    def resume(run: ResourceId, request: Request, owner: Owner) -> dict[str, Any]:
        repo.run(run, owner=owner)
        workers.check_demo_rate(request.client.host if request.client is not None else "unknown")
        workers.resume(run, owner=owner)
        return run_item(repo.run(run, owner=owner))

    @router.delete("/{run}", status_code=204)
    def delete(run: ResourceId, owner: Owner) -> Response:
        source_id = QueueConfig.model_validate_json(repo.run(run, owner=owner)["config"]).sourceId
        repo.delete_run(run, owner=owner)
        workers.delete_run_state(run, owner=owner, source_id=source_id)
        return Response(status_code=204)

    return router


def _history(workers: Runners, reader: ReadModel) -> APIRouter:
    router = APIRouter()
    repo = workers.repo

    @router.get("/{run}/summary")
    def get_summary(run: ResourceId, owner: Owner) -> dict[str, Any]:
        view = reader.summary(run, owner=owner)
        return summary(view, workers.settings.stale_after_seconds, latency=workers.latency_summary(run))

    @router.get("/{run}/timeline")
    def timeline(
        run: ResourceId,
        owner: Owner,
        start: Annotated[int, Query(alias="from", ge=0, le=MAX_MEDIA)] = 0,
        end: Annotated[int, Query(alias="to", ge=0, le=MAX_MEDIA)] = 299,
    ) -> list[dict[str, Any]]:
        repo.run(run, owner=owner)
        if not 0 <= end - start < _MAX_RANGE:
            raise ApiError(422, "validation_failed", "timeline must cover at most 500 seconds")
        return [dict(row) for row in reader.timeline(run, start, end)]

    @router.get("/{run}/events")
    def events(run: ResourceId, owner: Owner, limit: Limit = 50, offset: Offset = 0) -> dict[str, Any]:
        repo.run(run, owner=owner)
        rows = reader.events(run, limit + 1, offset)
        return {"items": [dict(row) for row in rows[:limit]], "next": offset + limit if len(rows) > limit else None}

    @router.get("/{run}/export.csv")
    def export(run: ResourceId, owner: Owner) -> Response:
        return _export(run_item(repo.run(run, owner=owner))["name"], reader, run)

    @router.get("/{run}/preview.jpg")
    def picture(run: ResourceId, owner: Owner) -> Response:
        repo.run(run, owner=owner)
        data = workers.picture(run)
        return Response(data, media_type="image/jpeg") if data else Response(status_code=204)

    @router.get("/{run}/overlay")
    def overlay(run: ResourceId, owner: Owner) -> Any:
        repo.run(run, owner=owner)
        data = workers.overlay(run)
        return data if data is not None else Response(status_code=204)

    return router


async def _measured(workers: Runners, reader: ReadModel, run: str, *, owner: str) -> RunView | None:
    """The run's current state, or None once the visitor's session or the run itself has gone."""
    if workers.visitors is not None and not await run_in_threadpool(workers.visitors.live, owner):
        return None
    try:
        return await run_in_threadpool(reader.summary, run, owner=owner)
    except NotFoundError:
        return None


def _stream(workers: Runners, reader: ReadModel) -> APIRouter:
    router = APIRouter()
    active: dict[str, int] = {}

    async def send(run: str, request: Request, owner: str) -> AsyncIterator[str]:
        try:
            while not await request.is_disconnected():
                view = await _measured(workers, reader, run, owner=owner)
                if view is None:
                    return
                payload = summary(
                    view, workers.settings.stale_after_seconds, latency=workers.latency_summary(run)
                )
                yield f"event: summary\ndata: {json.dumps(payload, separators=(',', ':'))}\n\n"
                if payload["status"] != "RUNNING":
                    return
                await asyncio.sleep(0.5)
        finally:
            remaining = active[run] - 1
            if remaining:
                active[run] = remaining
            else:
                active.pop(run)

    @router.get("/{run}/stream")
    async def stream(run: ResourceId, request: Request, owner: Owner) -> StreamingResponse:
        await run_in_threadpool(workers.repo.run, run, owner=owner)
        count = active.get(run, 0)
        if count >= _MAX_PER_RUN or sum(active.values()) >= _MAX_STREAMS:
            raise ApiError(429, "limit_reached", "live subscription capacity reached", headers={"Retry-After": "5"})
        active[run] = count + 1
        return StreamingResponse(send(run, request, owner), media_type="text/event-stream")

    return router
