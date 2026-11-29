"""Catalog, queue configuration and health routes."""

import re
from contextlib import closing
from typing import Annotated, Any

import cv2
from fastapi import APIRouter, Header, Query, Response

from queue_analytics.api.errors import ApiError
from queue_analytics.api.evaluation import evaluation_routes
from queue_analytics.api.present import queue_item
from queue_analytics.api.runs import run_routes
from queue_analytics.service.config import QueueConfig, ResourceId, SampleId
from queue_analytics.service.runner import Runners
from queue_analytics.store.read import ReadModel
from queue_analytics.vision.decode import iter_frames

_VERSION = re.compile(r'^"([1-9]\d{0,12})"$')


def _version(value: str | None) -> int:
    if value is None:
        raise ApiError(428, "precondition_required", "If-Match is required")
    match = _VERSION.fullmatch(value)
    if match is None:
        raise ApiError(400, "invalid_etag", "If-Match must be a strong version tag")
    return int(match.group(1))


def routes(workers: Runners, reader: ReadModel) -> APIRouter:
    router = APIRouter()
    router.include_router(_queues(workers), prefix="/api/v1")
    router.include_router(run_routes(workers, reader), prefix="/api/v1")
    router.include_router(evaluation_routes(workers), prefix="/api/v1")

    @router.get("/health/live")
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/health/ready")
    def ready() -> dict[str, str]:
        with workers.repo.db.connect() as db:
            db.execute("SELECT 1 FROM queue_configs LIMIT 1").fetchone()
        return {"status": "ready"}

    return router


def _queues(workers: Runners) -> APIRouter:
    router = APIRouter()
    repo = workers.repo

    @router.get("/catalog")
    def catalog() -> list[dict[str, Any]]:
        return [
            {
                "id": c.sample_id,
                "available": c.available,
                "fps": c.fps,
                "frames": c.frames,
                "width": c.width,
                "height": c.height,
                "split": c.split,
            }
            for c in workers.catalog.clips
        ]

    @router.get("/catalog/{sample}/frame.jpg")
    def frame(sample: SampleId) -> Response:
        clip = workers.catalog.get(sample)
        limits = workers.settings.video_limits
        workers.catalog.verify(clip, max_bytes=limits.max_bytes)
        with closing(iter_frames(clip.video_path, limits)) as frames:
            first = next(frames, None)
            if first is None:
                raise ApiError(422, "invalid_media", "sample contains no frames")
            ok, encoded = cv2.imencode(".jpg", first.image)
        if not ok:
            raise ApiError(422, "invalid_media", "sample preview is unavailable")
        return Response(encoded.tobytes(), media_type="image/jpeg")

    @router.post("/queues", status_code=201)
    def create(payload: QueueConfig, response: Response) -> dict[str, Any]:
        workers.catalog.get(payload.sourceId)
        key = repo.create_queue(payload.model_dump_json(), workers.settings.max_sources)
        response.headers["Location"] = f"/api/v1/queues/{key}"
        return get(key, response)

    @router.get("/queues")
    def queues(
        limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0, le=100_000)] = 0
    ) -> list[dict[str, Any]]:
        return [queue_item(row) for row in repo.list_queues(limit, offset)]

    @router.get("/queues/{queue}")
    def get(queue: ResourceId, response: Response) -> dict[str, Any]:
        item = queue_item(repo.queue(queue))
        response.headers["ETag"] = f'"{item["version"]}"'
        return item

    @router.patch("/queues/{queue}")
    def update(
        queue: ResourceId, payload: QueueConfig, response: Response, if_match: Annotated[str | None, Header()] = None
    ) -> dict[str, Any]:
        workers.catalog.get(payload.sourceId)
        repo.update_queue(queue, _version(if_match), payload.model_dump_json())
        return get(queue, response)

    @router.delete("/queues/{queue}", status_code=204)
    def delete(queue: ResourceId) -> Response:
        repo.delete_queue(queue)
        return Response(status_code=204)

    return router
