"""Bounded in-process queue workers. Recovery replays the verified clip from frame zero.

In public-demo mode every queue, run and upload belongs to a visitor, and a visitor's data goes when their session does.
"""

import logging
import threading
import time
from collections import deque
from contextlib import closing
from typing import Any

from queue_analytics.catalog import Catalog, CatalogError, ClipEntry
from queue_analytics.service.config import QueueConfig, StartRun
from queue_analytics.service.demo_limits import DemoLimiter
from queue_analytics.service.visitors import Visit, Visitors
from queue_analytics.settings import Settings
from queue_analytics.store.repo import ConflictError, LimitError, Operation, Progress, Repository
from queue_analytics.store.visitors import VisitorStore
from queue_analytics.vision.decode import DecodeError, iter_frames
from queue_analytics.vision.pipeline import (
    FrameResult,
    Pipeline,
    detection_confidence,
    detector_for,
    latency_summary,
    preview,
    tracker_for,
)
from queue_analytics.vision.uploads import UploadStore
from queue_analytics.vision.yolox import ModelError, verify_model

_log = logging.getLogger(__name__)
_MAX_PICTURES = 16
_MAX_LATENCY_RUNS = 16
_MAX_LATENCY_SAMPLES = 2000
_MAX_OVERLAY_RUNS = 16
_MAX_OVERLAY_FRAMES = 3600
_MAX_OVERLAY_TTL_S = 1800.0
_VISITOR_CACHED_RUNS = 4  # pictures, timings and overlays one demo visitor may hold at once
_VISITOR_UPLOADS = 3
_VISITOR_QUEUES = 20
_SWEEP_SECONDS = 30.0


class RateLimitError(LimitError):
    """Raised before video decode when a demo client hits rate or concurrency caps."""

    def __init__(self, message: str, *, retry_after: int) -> None:
        super().__init__(message)
        self.retry_after = retry_after


def _overlay_entry(seconds: float, width: int, height: int, result: FrameResult) -> dict[str, Any]:
    boxes = [
        {
            "trackId": track.track_id,
            "x1": round(track.box.x1 / width, 4),
            "y1": round(track.box.y1 / height, 4),
            "x2": round(track.box.x2 / width, 4),
            "y2": round(track.box.y2 / height, 4),
            "inQueue": track.track_id in result.in_queue,
            "confidence": round(track.confidence, 3),
        }
        for track in result.tracks
    ]
    return {"seconds": round(seconds, 3), "usable": result.detected.usable, "boxes": boxes}


class Runners:
    def __init__(self, repo: Repository, catalog: Catalog, settings: Settings) -> None:
        self.repo, self.catalog, self.settings = repo, catalog, settings
        self._lock = threading.RLock()
        self._workers: dict[str, tuple[threading.Thread, threading.Event]] = {}
        self._pictures: dict[str, bytes] = {}
        self._latencies: dict[str, deque[float]] = {}
        self._overlays: dict[str, tuple[float, dict[str, Any]]] = {}
        self._demo = settings.mode == "demo"
        self._overlay_ttl = min(
            settings.track_id_ttl_hours * 3600.0,
            float(settings.demo_ttl_seconds) if self._demo else _MAX_OVERLAY_TTL_S,
        )
        self.uploads = UploadStore(
            settings.data_dir / "uploads",
            ttl_seconds=self._overlay_ttl,
            per_owner=_VISITOR_UPLOADS if self._demo else None,
        )
        self._owners: dict[str, str] = {}
        self._visitor_store = VisitorStore(repo.db)
        self.visitors = Visitors(
            self._visitor_store, idle_seconds=settings.demo_ttl_seconds, limit=settings.demo_max_visitors
        ) if self._demo else None
        self._newcomers = DemoLimiter(
            rate_limit_requests=settings.demo_new_visitors_per_window,
            rate_limit_window_seconds=settings.demo_rate_limit_window_seconds,
            max_concurrent_uploads=1,
        )
        self._purge_lock = threading.Lock()
        self._limiter = DemoLimiter(
            rate_limit_requests=settings.demo_rate_limit_requests,
            rate_limit_window_seconds=settings.demo_rate_limit_window_seconds,
            max_concurrent_uploads=settings.demo_max_concurrent_uploads,
        )
        self._closing = threading.Event()

    @property
    def queue_limit_per_owner(self) -> int | None:
        return max(1, min(_VISITOR_QUEUES, self.settings.max_sources // 2)) if self._demo else None

    def new_visit(self, client_key: str) -> Visit:
        """A session for a newcomer. The peer address only bounds how fast sessions are made; it identifies no one."""
        assert self.visitors is not None
        retry = self._newcomers.check_rate(client_key)
        if retry is not None:
            raise RateLimitError("too many new demo visitors, try again shortly", retry_after=retry)
        visit = self.visitors.start()
        if visit is None:
            raise RateLimitError("the public demo is full, try again later", retry_after=60)
        return visit

    def purge(self, *, force: bool = False) -> None:
        """Public demo only: drop expired runs and uploads, then everything departed visitors owned."""
        if not self._demo or not (force or self._limiter.should_purge()):
            return
        with self._purge_lock:
            self.repo.purge_expired(self.settings.demo_ttl_seconds)
            for owner in self._visitor_store.departed(time.time(), holding=self.uploads.owners()):
                self._evict(owner)

    def _evict(self, owner: str) -> None:
        runs = self._visitor_store.run_ids(owner)
        with self._lock:
            active = [self._workers[run] for run in runs if run in self._workers]
        for _, cancel in active:
            cancel.set()
        for thread, _ in active:
            thread.join(timeout=5)
        self._visitor_store.remove(owner)
        self.uploads.discard(owner)
        for run in runs:
            self._forget(run)

    def keep_tidy(self) -> None:
        """Sweep on a timer too, so an abandoned visitor's data is removed even if nobody else calls."""
        if self._demo:
            threading.Thread(target=self._sweep, name="demo-cleanup", daemon=True).start()

    def _sweep(self) -> None:
        while not self._closing.wait(_SWEEP_SECONDS):
            try:
                self.purge(force=True)
            except Exception as error:
                _log.error("demo cleanup failed: %s", type(error).__name__)

    def admit_demo_upload(self, client_key: str) -> None:
        if not self._demo:
            return
        with self._lock:
            if self._closing.is_set() or len(self._workers) >= self.settings.max_concurrent_sessions:
                raise RateLimitError("public demo busy: active run capacity reached", retry_after=5)
        retry = self._limiter.acquire_upload(client_key)
        if retry is not None:
            raise RateLimitError("demo upload rate or concurrency limit reached", retry_after=retry)

    def release_demo_upload(self) -> None:
        if self._demo:
            self._limiter.release_upload()

    def check_demo_rate(self, client_key: str) -> None:
        if not self._demo:
            return
        retry = self._limiter.check_rate(client_key)
        if retry is not None:
            raise RateLimitError("demo request rate limit reached", retry_after=retry)

    def all_clips(self, *, owner: str) -> list[ClipEntry]:
        """The built-in samples, shared by everyone, then this owner's own uploads."""
        return [*self.catalog.clips, *self.uploads.list(owner=owner)]

    def resolve_clip(self, source_id: str, *, owner: str) -> ClipEntry:
        if source_id.startswith("up_"):
            return self.uploads.get(source_id, owner=owner)
        return self.catalog.get(source_id)

    def _forget(self, run: str) -> None:
        with self._lock:
            self._pictures.pop(run, None)
            self._latencies.pop(run, None)
            self._overlays.pop(run, None)
            self._owners.pop(run, None)

    def delete_run_state(self, run: str, *, owner: str, source_id: str | None = None) -> None:
        self._forget(run)
        if self._demo and source_id and source_id.startswith("up_"):
            self.uploads.delete(source_id, owner=owner)

    def _make_room(self, cache: dict[str, Any], run: str, capacity: int) -> None:
        """Before a new run enters a bounded cache: a demo visitor displaces their own runs, not other people's."""
        if run in cache:
            return
        owner = self._owners.get(run, "")
        mine = [key for key in cache if self._owners.get(key, "") == owner]
        if self._demo and len(mine) >= _VISITOR_CACHED_RUNS:
            cache.pop(mine[0])
        elif len(cache) >= capacity:
            cache.pop(next(iter(cache)))

    def _admit(self) -> None:
        if self._closing.is_set() or len(self._workers) >= self.settings.max_concurrent_sessions:
            raise LimitError("active run limit reached")

    def _check(self, config: QueueConfig, clip: ClipEntry) -> None:
        if not clip.available:
            raise FileNotFoundError("sample is unavailable")
        if self._demo and clip.duration_seconds > self.settings.demo_max_clip_seconds:
            raise LimitError("clip exceeds public demo duration limit")
        if config.detector == "yolox":
            verify_model(self.settings.model_path)

    def start(self, request: StartRun, *, owner: str, operation: Operation | None = None) -> tuple[str, bool]:
        """Start a run, or return the one this intent already started. The flag says which happened."""
        with self._lock:
            prior = self.repo.replayed(owner, "run", operation)
            if prior is not None:
                return prior, True
            self._admit()
            queue = self.repo.queue(request.queueId, owner=owner)
            config = QueueConfig.model_validate_json(queue["payload"])
            if config.sourceId != request.clipId:
                raise ConflictError("clip does not match queue configuration")
            clip = self.resolve_clip(config.sourceId, owner=owner)
            self._check(config, clip)
            limit = self.settings.max_sessions
            run = self.repo.create_run(queue, clip.sha256, request.speed, limit=limit, operation=operation)
            self._owners[run] = owner
            self._launch(run, config, clip, speed=request.speed)
            return run, False

    def resume(self, run: str, *, owner: str) -> None:
        with self._lock:
            row = self.repo.run(run, owner=owner)
            self._admit()
            config = QueueConfig.model_validate_json(row["config"])
            clip = self.resolve_clip(config.sourceId, owner=owner)
            if clip.sha256 != row["clip_hash"]:
                raise ConflictError("sample changed since this run started")
            self._check(config, clip)
            self.repo.resume(run, owner=owner)
            self._owners[run] = owner
            self._launch(run, config, clip, speed=row["speed"])

    def _launch(self, run: str, config: QueueConfig, clip: ClipEntry, *, speed: float) -> None:
        cancel = threading.Event()
        thread = threading.Thread(
            target=self._run, args=(run, config, clip), kwargs={"speed": speed, "cancel": cancel}, daemon=True
        )
        self._workers[run] = (thread, cancel)
        try:
            thread.start()
        except RuntimeError:
            self._workers.pop(run)
            self.repo.finish(run, "FAILED", error="worker_unavailable")
            raise

    def stop(self, run: str, *, owner: str) -> None:
        self.repo.run(run, owner=owner)
        with self._lock:
            found = self._workers.get(run)
            if found is not None:
                found[1].set()

    def picture(self, run: str) -> bytes | None:
        with self._lock:
            return self._pictures.get(run)

    def latency_summary(self, run: str) -> tuple[float, float] | None:
        with self._lock:
            samples = self._latencies.get(run)
            return latency_summary(list(samples)) if samples else None

    def _record_latency(self, run: str, latency_ms: float) -> None:
        with self._lock:
            samples = self._latencies.get(run)
            if samples is None:
                self._make_room(self._latencies, run, _MAX_LATENCY_RUNS)
                samples = deque(maxlen=_MAX_LATENCY_SAMPLES)
                self._latencies[run] = samples
            samples.append(latency_ms)

    def _set_picture(self, run: str, picture: bytes) -> None:
        with self._lock:
            self._make_room(self._pictures, run, _MAX_PICTURES)
            self._pictures.pop(run, None)  # re-inserted, so the newest picture is the last to be displaced
            self._pictures[run] = picture

    def shutdown(self) -> None:
        self._closing.set()
        with self._lock:
            workers = tuple(self._workers.values())
        for _, cancel in workers:
            cancel.set()
        for thread, _ in workers:
            thread.join(timeout=5)
        with self._lock:
            self._overlays.clear()
        self.uploads.clear()

    def overlay(self, run: str) -> dict[str, Any] | None:
        now = time.monotonic()
        with self._lock:
            expired = [k for k, (expires, _) in self._overlays.items() if expires <= now]
            for key in expired:
                self._overlays.pop(key)
            found = self._overlays.get(run)
            if found is None:
                return None
            payload = found[1]
            return {**payload, "frames": list(payload["frames"]), "events": list(payload["events"])}

    def _init_overlay(self, run: str, config: QueueConfig, clip: ClipEntry) -> None:
        with self._lock:
            self._make_room(self._overlays, run, _MAX_OVERLAY_RUNS)
            data: dict[str, Any] = {
                "clipId": config.sourceId,
                "width": clip.width,
                "height": clip.height,
                "durationSeconds": round(clip.duration_seconds, 3),
                "roiPolygon": [p.model_dump() for p in config.roiPolygon],
                "exitLine": config.exitLine.model_dump(),
                "frames": [],
                "events": [],
            }
            self._overlays[run] = (time.monotonic() + self._overlay_ttl, data)

    def _record_overlay(self, run: str, seconds: float, clip: ClipEntry, result: FrameResult) -> None:
        entry = _overlay_entry(seconds, clip.width, clip.height, result)
        events = [{"mediaSeconds": round(e.seconds, 3), "outcome": str(e.outcome)} for e in result.reading.events]
        with self._lock:
            found = self._overlays.get(run)
            if found is None:
                return
            _, data = found
            if len(data["frames"]) < _MAX_OVERLAY_FRAMES:
                data["frames"].append(entry)
            data["events"].extend(events)
            self._overlays[run] = (time.monotonic() + self._overlay_ttl, data)

    def _finish_overlay_events(self, run: str, events: tuple[Any, ...]) -> None:
        if not events:
            return
        items = [{"mediaSeconds": round(e.seconds, 3), "outcome": str(e.outcome)} for e in events]
        with self._lock:
            found = self._overlays.get(run)
            if found is not None:
                found[1]["events"].extend(items)
                self._overlays[run] = (time.monotonic() + self._overlay_ttl, found[1])

    def _run(self, run: str, config: QueueConfig, clip: ClipEntry, *, speed: float, cancel: threading.Event) -> None:
        try:
            self._process(run, config, clip, speed=speed, cancel=cancel)
        except (FileNotFoundError, CatalogError, DecodeError, ModelError, LimitError) as error:
            self.repo.finish(run, "FAILED", error=_failure(error))
        except Exception as error:
            _log.error("queue run failed: %s", type(error).__name__)
            self.repo.finish(run, "FAILED", error="worker_unavailable")
        finally:
            with self._lock:
                self._workers.pop(run, None)

    def _process(
        self, run: str, config: QueueConfig, clip: ClipEntry, *, speed: float, cancel: threading.Event
    ) -> None:
        self.catalog.verify(clip, max_bytes=self.settings.video_limits.max_bytes)
        detect_score = detection_confidence(config.confidence, config.tracker)
        setup = Pipeline(
            detector_for(config.detector, self.settings.model_path, detect_score, nms_iou=config.nmsIou),
            config.rules(),
            confidence=config.confidence,
            tracker=tracker_for(config.tracker, confidence=config.confidence),
        )
        self._init_overlay(run, config, clip)
        start = time.monotonic()
        cpu_start = time.thread_time()
        seen = False
        with closing(iter_frames(clip.video_path, self.settings.video_limits, stride=config.frameStride)) as frames:
            for frame in frames:
                if cancel.wait(max(0, start + frame.media_seconds / speed - time.monotonic())):
                    break
                if self._demo and time.thread_time() - cpu_start > self.settings.demo_max_cpu_seconds:
                    raise LimitError("run exceeded public demo CPU budget")
                seen = True
                result = setup.accept(frame)
                self._record_latency(run, result.latency_ms)
                self._record_overlay(run, frame.media_seconds, clip, result)
                self.repo.checkpoint(
                    run,
                    Progress(frame.index, frame.media_seconds, result.reading),
                    self.settings.max_events_per_session,
                )
                if frame.index % 3 == 0:
                    self._set_picture(run, preview(frame, setup.engine.rules, result.tracks))
        if not seen and not cancel.is_set():
            raise DecodeError("no video frames decoded")
        if self._closing.is_set():
            self.repo.finish(run, "INTERRUPTED")
        else:
            status = "STOPPED" if cancel.is_set() else "COMPLETED"
            tail = setup.engine.finish()
            self._finish_overlay_events(run, tail)
            self.repo.finish(run, status, events=tail, limit=self.settings.max_events_per_session)


def _failure(error: Exception) -> str:
    return {
        FileNotFoundError: "source_unavailable",
        CatalogError: "sample_modified",
        DecodeError: "invalid_media",
        ModelError: "model_unavailable",
        LimitError: "limit_reached",
    }.get(type(error), "worker_unavailable")
