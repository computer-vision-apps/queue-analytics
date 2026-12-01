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
from queue_analytics.api.present import run_item, summary
from queue_analytics.service.config import QueueConfig, ResourceId, StartRun
from queue_analytics.service.runner import Runners
from queue_analytics.store.read import ReadModel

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
    def start(payload: StartRun, request: Request, response: Response) -> dict[str, Any]:
        workers.check_demo_rate(request.client.host if request.client is not None else "unknown")
        key = workers.start(payload)
        response.headers["Location"] = f"/api/v1/queue-runs/{key}"
        return run_item(repo.run(key))

    @router.get("")
    def runs(limit: Limit = 50, offset: Offset = 0) -> list[dict[str, Any]]:
        return [run_item(row) for row in repo.list_runs(limit, offset)]

    @router.get("/{run}")
    def get(run: ResourceId) -> dict[str, Any]:
        return run_item(repo.run(run))

    @router.post("/{run}/stop")
    def stop(run: ResourceId) -> dict[str, Any]:
        workers.stop(run)
        return run_item(repo.run(run))

    @router.post("/{run}/resume", status_code=202)
    def resume(run: ResourceId, request: Request) -> dict[str, Any]:
        workers.check_demo_rate(request.client.host if request.client is not None else "unknown")
        workers.resume(run)
        return run_item(repo.run(run))

    @router.delete("/{run}", status_code=204)
    def delete(run: ResourceId) -> Response:
        source_id = QueueConfig.model_validate_json(repo.run(run)["config"]).sourceId
        repo.delete_run(run)
        workers.delete_run_state(run, source_id=source_id)
        return Response(status_code=204)

    return router


def _history(workers: Runners, reader: ReadModel) -> APIRouter:
    router = APIRouter()
    repo = workers.repo

    @router.get("/{run}/summary")
    def get_summary(run: ResourceId) -> dict[str, Any]:
        return summary(
            reader.summary(run), workers.settings.stale_after_seconds, latency=workers.latency_summary(run)
        )

    @router.get("/{run}/timeline")
    def timeline(
        run: ResourceId,
        start: Annotated[int, Query(alias="from", ge=0, le=MAX_MEDIA)] = 0,
        end: Annotated[int, Query(alias="to", ge=0, le=MAX_MEDIA)] = 299,
    ) -> list[dict[str, Any]]:
        repo.run(run)
        if not 0 <= end - start < _MAX_RANGE:
            raise ApiError(422, "validation_failed", "timeline must cover at most 500 seconds")
        return [dict(row) for row in reader.timeline(run, start, end)]

    @router.get("/{run}/events")
    def events(run: ResourceId, limit: Limit = 50, offset: Offset = 0) -> dict[str, Any]:
        repo.run(run)
        rows = reader.events(run, limit + 1, offset)
        return {"items": [dict(row) for row in rows[:limit]], "next": offset + limit if len(rows) > limit else None}

    @router.get("/{run}/export.csv")
    def export(run: ResourceId) -> Response:
        return _export(run_item(repo.run(run))["name"], reader, run)

    @router.get("/{run}/preview.jpg")
    def picture(run: ResourceId) -> Response:
        repo.run(run)
        data = workers.picture(run)
        return Response(data, media_type="image/jpeg") if data else Response(status_code=204)

    @router.get("/{run}/overlay")
    def overlay(run: ResourceId) -> Any:
        repo.run(run)
        data = workers.overlay(run)
        return data if data is not None else Response(status_code=204)

    return router


def _stream(workers: Runners, reader: ReadModel) -> APIRouter:
    router = APIRouter()
    active: dict[str, int] = {}

    async def send(run: str, request: Request) -> AsyncIterator[str]:
        try:
            while not await request.is_disconnected():
                view = await run_in_threadpool(reader.summary, run)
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
    async def stream(run: ResourceId, request: Request) -> StreamingResponse:
        await run_in_threadpool(workers.repo.run, run)
        count = active.get(run, 0)
        if count >= _MAX_PER_RUN or sum(active.values()) >= _MAX_STREAMS:
            raise ApiError(429, "limit_reached", "live subscription capacity reached", headers={"Retry-After": "5"})
        active[run] = count + 1
        return StreamingResponse(send(run, request), media_type="text/event-stream")

    return router
