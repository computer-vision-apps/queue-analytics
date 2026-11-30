"""Streamed local video upload store with container sniffing, probing, and TTL eviction."""

from __future__ import annotations

import hashlib
import threading
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import closing
from pathlib import Path

import numpy as np

from queue_analytics.catalog import CatalogError, ClipEntry
from queue_analytics.vision.decode import (
    DecodeError,
    VideoLimits,
    container_extension,
    iter_frames,
    probe_video,
)
from queue_analytics.vision.types import VideoFrame

_DEFAULT_BRIGHTNESS = 18.0
_MAX_SCAN_FRAMES = 90
_HEADER_PROBE_BYTES = 16


class UploadTooLargeError(ValueError):
    """Raised while streaming when an upload exceeds max_bytes."""


def first_usable_frame(
    path: Path,
    limits: VideoLimits,
    *,
    min_brightness: float = _DEFAULT_BRIGHTNESS,
    max_scan: int = _MAX_SCAN_FRAMES,
) -> VideoFrame:
    """Return the first non-obstructed frame, falling back to frame 0 if all scanned frames are dark."""
    fallback: VideoFrame | None = None
    with closing(iter_frames(path, limits)) as frames:
        for count, frame in enumerate(frames):
            if fallback is None:
                fallback = frame
            if float(np.mean(frame.image)) >= min_brightness:
                return frame
            if count + 1 >= max_scan:
                break
    if fallback is None:
        raise DecodeError("clip contains no decodable frames")
    return fallback


def _sniff_header(head: bytearray, chunk: bytes, ext: str | None) -> str | None:
    if ext is not None:
        return ext
    head.extend(chunk[: max(_HEADER_PROBE_BYTES - len(head), 0)])
    if len(head) < _HEADER_PROBE_BYTES:
        return None
    detected = container_extension(bytes(head))
    if detected is None:
        raise DecodeError("file is not a supported video container")
    return detected


async def stream_to_file(
    chunks: AsyncIterator[bytes], target: Path, *, max_bytes: int
) -> tuple[str, str]:
    """Stream chunks to a temporary file while verifying container magic bytes and size."""
    head = bytearray()
    total = 0
    digest = hashlib.sha256()
    ext: str | None = None
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("wb") as handle:
            async for chunk in chunks:
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise UploadTooLargeError("uploaded clip exceeds maximum size")
                ext = _sniff_header(head, chunk, ext)
                digest.update(chunk)
                handle.write(chunk)
        if total == 0:
            raise DecodeError("uploaded clip is empty")
        ext = ext or container_extension(bytes(head))
        if ext is None:
            raise DecodeError("file is not a supported video container")
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return ext, digest.hexdigest()


class UploadStore:
    """Bounded temporary store for uploaded clips held under data_dir/uploads with strict TTL."""

    def __init__(self, directory: Path, *, max_uploads: int = 16, ttl_seconds: float = 1800.0) -> None:
        self._dir = directory
        self._max = max_uploads
        self._ttl = min(ttl_seconds, 1800.0)
        self._lock = threading.RLock()
        self._items: dict[str, tuple[float, ClipEntry]] = {}

    def _evict_expired(self) -> None:
        now = time.monotonic()
        stale = [key for key, (expires, _) in self._items.items() if expires <= now]
        for key in stale:
            _, entry = self._items.pop(key)
            entry.video_path.unlink(missing_ok=True)

    def list(self) -> list[ClipEntry]:
        with self._lock:
            self._evict_expired()
            return [entry for _, entry in self._items.values()]

    def get(self, sample_id: str) -> ClipEntry:
        with self._lock:
            self._evict_expired()
            found = self._items.get(sample_id)
            if found is None:
                raise CatalogError("unknown uploaded clip")
            return found[1]

    def register(
        self, staging_path: Path, ext: str, sha256: str, limits: VideoLimits
    ) -> ClipEntry:
        upload_id = f"up_{uuid.uuid4().hex}"
        self._dir.mkdir(parents=True, exist_ok=True)
        dest = self._dir / f"{upload_id}{ext}"
        try:
            staging_path.replace(dest)
            info = probe_video(dest, limits)
            first_usable_frame(dest, limits)
        except Exception:
            staging_path.unlink(missing_ok=True)
            dest.unlink(missing_ok=True)
            raise
        entry = ClipEntry(
            sample_id=upload_id,
            title=upload_id,
            video_path=dest,
            truth_path=dest,
            sha256=sha256,
            width=info.width,
            height=info.height,
            fps=info.fps,
            frames=max(info.declared_frames, 1),
            conditions=(),
            split="uploaded",
            license="Local upload",
            annotation="Operator upload",
            subjects="Unverified local media",
            expected_in=0,
            expected_out=0,
        )
        with self._lock:
            self._evict_expired()
            while len(self._items) >= self._max:
                oldest = next(iter(self._items))
                _, evicted = self._items.pop(oldest)
                evicted.video_path.unlink(missing_ok=True)
            self._items[upload_id] = (time.monotonic() + self._ttl, entry)
        return entry

    def delete(self, sample_id: str) -> bool:
        with self._lock:
            found = self._items.pop(sample_id, None)
            if found is None:
                return False
            found[1].video_path.unlink(missing_ok=True)
            return True

    def clear(self) -> None:
        with self._lock:
            for _, entry in self._items.values():
                entry.video_path.unlink(missing_ok=True)
            self._items.clear()
        if self._dir.is_dir():
            for path in self._dir.iterdir():
                if path.is_file():
                    path.unlink(missing_ok=True)
