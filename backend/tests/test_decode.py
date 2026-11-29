"""Decoding is bounded: limits are checked on probe and again on the frames actually read."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from queue_analytics.vision.decode import DecodeError, VideoLimits, iter_frames, probe_video

LIMITS = VideoLimits(
    max_bytes=5_000_000, max_width=640, max_height=480, max_frames=200, max_duration_s=60, min_fps=1, max_fps=60
)


def make_video(path: Path, frames: int = 20, size: tuple[int, int] = (64, 48), fps: float = 10.0) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"mp4v"), fps, size)
    for index in range(frames):
        writer.write(np.full((size[1], size[0], 3), index * 10 % 255, np.uint8))
    writer.release()
    return path


def test_probe_reports_the_stream_properties(tmp_path: Path) -> None:
    info = probe_video(make_video(tmp_path / "a.mp4"), LIMITS)
    assert (info.width, info.height) == (64, 48)
    assert info.fps == pytest.approx(10.0)
    assert info.declared_frames == 20
    assert info.duration_s == pytest.approx(2.0)


def test_probe_rejects_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(DecodeError, match="not found"):
        probe_video(tmp_path / "none.mp4", LIMITS)


def test_probe_rejects_a_file_that_is_not_a_video(tmp_path: Path) -> None:
    path = tmp_path / "fake.mp4"
    path.write_bytes(b"this is plain text, not a container" * 20)
    with pytest.raises(DecodeError, match="not a supported video container"):
        probe_video(path, LIMITS)


def test_probe_rejects_an_extension_outside_the_allowlist(tmp_path: Path) -> None:
    path = make_video(tmp_path / "a.mp4")
    renamed = path.rename(tmp_path / "a.exe")
    with pytest.raises(DecodeError, match="extension"):
        probe_video(renamed, LIMITS)


def test_probe_rejects_an_oversized_file_before_opening_it(tmp_path: Path) -> None:
    path = make_video(tmp_path / "a.mp4")
    with pytest.raises(DecodeError, match="file is larger"):
        probe_video(path, VideoLimits(max_bytes=100, max_width=640, max_height=480, max_frames=200, max_duration_s=60))


def test_probe_rejects_oversized_dimensions(tmp_path: Path) -> None:
    path = make_video(tmp_path / "a.mp4", size=(128, 96))
    small = VideoLimits(max_bytes=5_000_000, max_width=100, max_height=100, max_frames=200, max_duration_s=60)
    with pytest.raises(DecodeError, match="dimensions"):
        probe_video(path, small)


def test_probe_rejects_too_many_declared_frames(tmp_path: Path) -> None:
    path = make_video(tmp_path / "a.mp4", frames=30)
    few = VideoLimits(max_bytes=5_000_000, max_width=640, max_height=480, max_frames=10, max_duration_s=60)
    with pytest.raises(DecodeError, match="too many frames"):
        probe_video(path, few)


def test_probe_rejects_too_long_a_duration(tmp_path: Path) -> None:
    path = make_video(tmp_path / "a.mp4", frames=30, fps=2.0)
    short = VideoLimits(max_bytes=5_000_000, max_width=640, max_height=480, max_frames=200, max_duration_s=5)
    with pytest.raises(DecodeError, match="too long"):
        probe_video(path, short)


def test_probe_rejects_an_implausible_frame_rate(tmp_path: Path) -> None:
    path = make_video(tmp_path / "a.mp4", fps=120.0)
    with pytest.raises(DecodeError, match="frame rate"):
        probe_video(path, LIMITS)


def test_iter_frames_yields_every_frame_with_media_time(tmp_path: Path) -> None:
    path = make_video(tmp_path / "a.mp4", frames=12)
    frames = list(iter_frames(path, LIMITS))
    assert [f.index for f in frames] == list(range(12))
    assert frames[5].media_seconds == pytest.approx(0.5)
    assert frames[0].image.shape == (48, 64, 3)


def test_iter_frames_honours_stride_and_start(tmp_path: Path) -> None:
    path = make_video(tmp_path / "a.mp4", frames=12)
    assert [f.index for f in iter_frames(path, LIMITS, start=4, stride=2)] == [4, 6, 8, 10]


def test_iter_frames_stops_at_the_real_frame_limit_even_if_metadata_lies(tmp_path: Path) -> None:
    path = make_video(tmp_path / "a.mp4", frames=30)
    # Pretend the container declared fewer frames than it holds: the hard cap still applies to what is read.
    capped = VideoLimits(max_bytes=5_000_000, max_width=640, max_height=480, max_frames=10, max_duration_s=60)
    with pytest.raises(DecodeError, match="too many frames"):
        list(iter_frames(path, capped, check_declared=False))


def test_iter_frames_rejects_a_negative_start(tmp_path: Path) -> None:
    path = make_video(tmp_path / "a.mp4")
    with pytest.raises(DecodeError, match="start"):
        list(iter_frames(path, LIMITS, start=-1))


def test_iter_frames_rejects_a_bad_stride(tmp_path: Path) -> None:
    path = make_video(tmp_path / "a.mp4")
    with pytest.raises(DecodeError, match="stride"):
        list(iter_frames(path, LIMITS, stride=0))


def test_iter_frames_downscales_when_asked(tmp_path: Path) -> None:
    path = make_video(tmp_path / "a.mp4", size=(128, 96))
    (first, *_) = list(iter_frames(path, LIMITS, max_width=64))
    assert first.image.shape == (48, 64, 3)
