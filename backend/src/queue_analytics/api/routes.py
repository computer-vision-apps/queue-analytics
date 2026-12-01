"""Catalog, upload, queue configuration and health routes."""

import re
import uuid
from typing import Annotated, Any

import cv2
from fastapi import APIRouter, Header, Query, Request, Response
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from queue_analytics.api.errors import ApiError
from queue_analytics.api.evaluation import evaluation_routes
from queue_analytics.api.present import queue_item
from queue_analytics.api.runs import run_routes
from queue_analytics.catalog import ClipEntry
from queue_analytics.service.config import QueueConfig, ResourceId, SampleId
from queue_analytics.service.runner import Runners
from queue_analytics.store.read import ReadModel
from queue_analytics.vision.decode import DecodeError
from queue_analytics.vision.uploads import UploadTooLargeError, first_usable_frame, stream_to_file

_VERSION = re.compile(r'^"([1-9]\d{0,12})"$')


def _clip_dict(clip: ClipEntry) -> dict[str, Any]:
    return {
        "id": clip.sample_id,
        "available": clip.available,
        "fps": clip.fps,
        "frames": clip.frames,
        "width": clip.width,
        "height": clip.height,
        "split": clip.split,
    }


def _version(value: str | None) -> int:
    if value is None:
        raise ApiError(428, "precondition_required", "If-Match is required")
    match = _VERSION.fullmatch(value)
    if match is None:
        raise ApiError(400, "invalid_etag", "If-Match must be a strong version tag")
    return int(match.group(1))


def routes(workers: Runners, reader: ReadModel) -> APIRouter:
    router = APIRouter()
    router.include_router(_media(workers), prefix="/api/v1")
    router.include_router(_queues(workers), prefix="/api/v1")
    router.include_router(run_routes(workers, reader), prefix="/api/v1")
    router.include_router(evaluation_routes(workers), prefix="/api/v1")

    @router.get("/api/v1/meta")
    def meta() -> dict[str, Any]:
        return {
            "mode": workers.settings.mode,
            "webcamEnabled": False,
            "maxUploadBytes": workers.settings.video_limits.max_bytes,
            "maxClipSeconds": workers.settings.video_limits.max_duration_s,
            "uploadTtlSeconds": workers.settings.demo_ttl_seconds if workers.settings.mode == "demo" else 1800,
            "banner": workers.settings.mode == "demo",
        }

    @router.get("/health/live")
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/health/ready")
    def ready() -> dict[str, str]:
        with workers.repo.db.connect() as db:
            db.execute("SELECT 1 FROM queue_configs LIMIT 1").fetchone()
        return {"status": "ready"}

    return router


def _media(workers: Runners) -> APIRouter:
    router = APIRouter()

    @router.get("/catalog")
    def catalog() -> list[dict[str, Any]]:
        return [_clip_dict(c) for c in workers.all_clips()]

    @router.get("/catalog/{sample}/frame.jpg")
    def frame(sample: SampleId) -> Response:
        clip = workers.resolve_clip(sample)
        limits = workers.settings.video_limits
        workers.catalog.verify(clip, max_bytes=limits.max_bytes)
        usable = first_usable_frame(clip.video_path, limits)
        ok, encoded = cv2.imencode(".jpg", usable.image)
        if not ok:
            raise ApiError(422, "invalid_media", "sample preview is unavailable")
        return Response(encoded.tobytes(), media_type="image/jpeg")

    @router.get("/catalog/{sample}/video")
    def video(sample: SampleId) -> FileResponse:
        clip = workers.resolve_clip(sample)
        limits = workers.settings.video_limits
        workers.catalog.verify(clip, max_bytes=limits.max_bytes)
        media = "video/webm" if clip.video_path.suffix.lower() == ".webm" else "video/mp4"
        return FileResponse(clip.video_path, media_type=media)

    @router.post("/uploads", status_code=201)
    async def upload(request: Request, response: Response) -> dict[str, Any]:
        client_key = request.client.host if request.client is not None else "unknown"
        workers.admit_demo_upload(client_key)
        limits = workers.settings.video_limits
        staging = workers.settings.data_dir / "uploads" / f"staging_{uuid.uuid4().hex}"
        try:
            ext, sha256 = await stream_to_file(request.stream(), staging, max_bytes=limits.max_bytes)
            clip = await run_in_threadpool(workers.uploads.register, staging, ext, sha256, limits)
        except UploadTooLargeError as error:
            raise ApiError(413, "payload_too_large", str(error)) from error
        except DecodeError as error:
            raise ApiError(422, "invalid_media", str(error)) from error
        finally:
            workers.release_demo_upload()
        response.headers["Location"] = f"/api/v1/catalog/{clip.sample_id}/frame.jpg"
        return _clip_dict(clip)

    @router.delete("/uploads/{sample}", status_code=204)
    def remove_upload(sample: SampleId) -> Response:
        if not workers.uploads.delete(sample):
            raise ApiError(404, "not_found", "uploaded clip could not be found")
        return Response(status_code=204)

    return router


def _queues(workers: Runners) -> APIRouter:
    router = APIRouter()
    repo = workers.repo

    @router.post("/queues", status_code=201)
    def create(payload: QueueConfig, response: Response) -> dict[str, Any]:
        workers.resolve_clip(payload.sourceId)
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
        workers.resolve_clip(payload.sourceId)
        repo.update_queue(queue, _version(if_match), payload.model_dump_json())
        return get(queue, response)

    @router.delete("/queues/{queue}", status_code=204)
    def delete(queue: ResourceId) -> Response:
        repo.delete_queue(queue)
        return Response(status_code=204)

    return router
