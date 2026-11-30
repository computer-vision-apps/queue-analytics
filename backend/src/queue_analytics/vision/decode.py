"""Bounded video decoding.

Container metadata is only a hint, so the limits are enforced twice: once on the probe, and again on the
frames actually decoded. Only local files with an allowlisted extension and container signature are opened.
"""

from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import cv2

from queue_analytics.vision.types import Image, VideoFrame

ALLOWED_EXTENSIONS = frozenset({".mp4", ".webm"})
_MP4_BRAND_OFFSET = 4
_EBML_MAGIC = b"\x1a\x45\xdf\xa3"


class DecodeError(ValueError):
    """The video cannot be decoded within the configured bounds."""


@dataclass(frozen=True, slots=True)
class VideoLimits:
    max_bytes: int
    max_width: int
    max_height: int
    max_frames: int
    max_duration_s: float
    min_fps: float = 1.0
    max_fps: float = 60.0


@dataclass(frozen=True, slots=True)
class VideoInfo:
    width: int
    height: int
    fps: float
    declared_frames: int
    duration_s: float


def container_extension(head: bytes) -> str | None:
    """Return '.mp4' or '.webm' when header bytes match an allowlisted container signature."""
    if len(head) >= _MP4_BRAND_OFFSET + 4 and head[_MP4_BRAND_OFFSET : _MP4_BRAND_OFFSET + 4] == b"ftyp":
        return ".mp4"
    if head.startswith(_EBML_MAGIC):
        return ".webm"
    return None


def _check_file(path: Path, limits: VideoLimits) -> None:
    if not path.is_file():
        raise DecodeError("video file not found")
    if path.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise DecodeError("video file extension is not allowed")
    if path.stat().st_size > limits.max_bytes:
        raise DecodeError("video file is larger than the allowed size")
    with path.open("rb") as handle:
        head = handle.read(16)
    if container_extension(head) is None:
        raise DecodeError("file is not a supported video container")


def _check_stream(info: VideoInfo, limits: VideoLimits, *, check_declared: bool) -> None:
    if not 0 < info.width <= limits.max_width or not 0 < info.height <= limits.max_height:
        raise DecodeError("video dimensions are outside the allowed range")
    if not limits.min_fps <= info.fps <= limits.max_fps:
        raise DecodeError("video frame rate is outside the allowed range")
    if check_declared and info.declared_frames > limits.max_frames:
        raise DecodeError("video has too many frames")
    if check_declared and info.duration_s > limits.max_duration_s:
        raise DecodeError("video is too long")


def probe_video(path: Path, limits: VideoLimits, *, check_declared: bool = True) -> VideoInfo:
    _check_file(path, limits)
    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():
            raise DecodeError("file is not a supported video container")
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        declared = max(int(capture.get(cv2.CAP_PROP_FRAME_COUNT)), 0)
        info = VideoInfo(
            width=int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
            height=int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            fps=fps,
            declared_frames=declared,
            duration_s=declared / fps if fps > 0 else 0.0,
        )
    finally:
        capture.release()
    _check_stream(info, limits, check_declared=check_declared)
    return info


def _scaled(image: Image, max_width: int | None) -> Image:
    height, width = image.shape[:2]
    if max_width is None or width <= max_width:
        return image
    scaled = cv2.resize(image, (max_width, max(round(height * max_width / width), 1)), interpolation=cv2.INTER_AREA)
    return cast(Image, scaled)


def iter_frames(
    path: Path,
    limits: VideoLimits,
    *,
    start: int = 0,
    stride: int = 1,
    max_width: int | None = None,
    check_declared: bool = True,
) -> Generator[VideoFrame]:
    """Yield frames ``start, start+stride, ...``. Skipped frames are grabbed, not decoded, but still counted."""
    if start < 0:
        raise DecodeError("start frame must not be negative")
    if stride < 1:
        raise DecodeError("stride must be at least 1")
    info = probe_video(path, limits, check_declared=check_declared)
    capture = cv2.VideoCapture(str(path))
    try:
        index = 0
        while True:
            if index >= limits.max_frames:
                if capture.grab():
                    raise DecodeError("video has too many frames")
                return
            if index < start or (index - start) % stride != 0:
                if not capture.grab():
                    return
            else:
                ok, image = capture.read()
                if not ok:
                    return
                if image.shape[1] != info.width or image.shape[0] != info.height:
                    raise DecodeError("video frame size changed mid-stream")
                yield VideoFrame(index, _scaled(cast(Image, image), max_width), index / info.fps)
            index += 1
    finally:
        capture.release()
