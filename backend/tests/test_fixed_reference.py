"""A fixed scene reference cannot judge abrupt exposure shifts."""
from pathlib import Path

import numpy as np
import pytest

from queue_analytics.vision import yolox
from queue_analytics.vision.motion import MotionConfig
from queue_analytics.vision.pipeline import detector_for
from queue_analytics.vision.reference import ReferenceDetector
from queue_analytics.vision.types import Box, Detection, FrameDetections, VideoFrame
from queue_analytics.vision.yolox import YoloxDetector


def test_reference_flags_exposure_as_unusable_instead_of_empty() -> None:
    detector = ReferenceDetector(MotionConfig())
    base = np.full((90, 160, 3), 80, dtype=np.uint8)
    bright = np.full_like(base, 170)
    assert not detector.detect(VideoFrame(0, base, 0)).usable
    clean = detector.detect(VideoFrame(1, base, 0.1))
    assert clean.usable
    assert clean.detections == []
    shifted = detector.detect(VideoFrame(2, bright, 0.2))
    assert not shifted.usable
    assert shifted.reason == "global_change"


def test_pretrained_pipeline_shapes_without_external_weights(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class EmptyNetwork:
        def __init__(self):
            self.shape = None

        def setInput(self, blob) -> None:
            self.shape = blob.shape

        @staticmethod
        def getUnconnectedOutLayersNames() -> tuple[str]:
            return ("fixture",)

        def forward(self, layers):
            assert layers == ("fixture",)
            assert self.shape == (1, 3, 640, 640)
            output = np.zeros((1, 8400, 85), dtype=np.float32)
            output[0, 0, [4, 5]] = 1
            return (output,)

    monkeypatch.setattr(yolox, "verify_model", lambda _path: None)
    monkeypatch.setattr(yolox.cv2.dnn, "readNetFromONNX", lambda _path: EmptyNetwork())
    network = YoloxDetector(tmp_path / "isolated-test-double.onnx")
    image = np.full((90, 160, 3), 80, dtype=np.uint8)
    found = network.detect(VideoFrame(0, image, 0))
    assert found.usable
    assert len(found.detections) == 1
    network.reset()


def test_reference_refuses_non_empty_initial_frame_until_empty(tmp_path: Path) -> None:
    class StubPersonDetector:
        name = "stub"

        def __init__(self) -> None:
            self.sequences = [
                FrameDetections([Detection(Box(10, 10, 40, 80), 0.85)], usable=True),
                FrameDetections([], usable=False, reason="sensor_issue"),
                FrameDetections([], usable=True),
            ]
            self.reset_calls = 0

        def reset(self) -> None:
            self.reset_calls += 1

        def detect(self, _frame: VideoFrame) -> FrameDetections:
            return self.sequences.pop(0)

    stub = StubPersonDetector()
    detector = ReferenceDetector(MotionConfig(), person_detector=stub)
    empty = np.full((90, 160, 3), 80, dtype=np.uint8)
    first = detector.detect(VideoFrame(0, empty, 0.0))
    assert not first.usable
    assert first.reason == "non_empty_calibration"
    second = detector.detect(VideoFrame(1, empty, 0.1))
    assert not second.usable
    assert second.reason == "non_empty_calibration"
    calibrating = detector.detect(VideoFrame(2, empty, 0.2))
    assert not calibrating.usable
    assert calibrating.reason == "calibrating"
    clean = detector.detect(VideoFrame(3, empty, 0.3))
    assert clean.usable
    assert clean.detections == []
    detector.reset()
    assert stub.reset_calls == 1

    corrupt = tmp_path / "broken.onnx"
    corrupt.write_bytes(b"corrupt")
    fallback = detector_for("reference", corrupt, 0.3)
    assert isinstance(fallback, ReferenceDetector)
    missing = detector_for("reference", tmp_path / "missing.onnx", 0.3)
    assert isinstance(missing, ReferenceDetector)
    large_empty = np.full((160, 128, 3), 90, dtype=np.uint8)
    assert fallback.detect(VideoFrame(0, large_empty, 0.0)).reason == "calibrating"
    assert fallback.detect(VideoFrame(1, large_empty, 0.1)).usable
