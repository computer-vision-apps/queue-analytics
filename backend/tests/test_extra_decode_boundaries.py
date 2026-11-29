"""Check clean EOF while seeking and reject media that cannot open or changes size."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from test_http_workflow import ROOT

from queue_analytics.vision import decode
from queue_analytics.vision.decode import DecodeError, VideoLimits

LIMITS = VideoLimits(2_000_000, 640, 360, 200, 30)


def test_skipping_beyond_eof_is_empty_and_invalid_container_cannot_open(tmp_path: Path) -> None:
    clip = ROOT / "samples/orderly.mp4"
    assert list(decode.iter_frames(clip, replace(LIMITS, max_frames=300), start=250)) == []
    malformed = tmp_path / "malformed.mp4"
    malformed.write_bytes(b"\x00\x00\x00\x08ftyp")
    with pytest.raises(DecodeError, match="supported video container"):
        decode.probe_video(malformed, LIMITS)


def test_a_frame_with_different_shape_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    class ChangedCapture:
        @staticmethod
        def read():
            return True, np.zeros((16, 16, 3), dtype=np.uint8)

        @staticmethod
        def release() -> None:
            return None

    monkeypatch.setattr(decode, "probe_video", lambda *_args, **_kwargs: decode.VideoInfo(100, 100, 12, 1, .1))
    monkeypatch.setattr(decode.cv2, "VideoCapture", lambda _name: ChangedCapture())
    with pytest.raises(DecodeError, match="frame size changed"):
        list(decode.iter_frames(ROOT / "samples/orderly.mp4", LIMITS))
