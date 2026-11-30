"""The pretrained detector adapter: pure decoding is tested synthetically, the real model only if present."""

import hashlib
from pathlib import Path

import numpy as np
import pytest

from queue_analytics.vision import yolox
from queue_analytics.vision.pipeline import detector_for, latency_summary
from queue_analytics.vision.types import VideoFrame
from queue_analytics.vision.yolox import (
    MODEL_SHA256,
    ModelError,
    OnnxruntimeYoloxDetector,
    decode_yolox,
    grid_and_strides,
    letterbox,
    verify_model,
)

MODEL = Path(__file__).resolve().parents[2] / "models" / "object_detection_yolox_2022nov.onnx"


def raw_output(*cells: tuple[int, float, float, float, float, float, int]) -> np.ndarray:
    """Build a (1, 8400, 85) output. Each cell: (index, dx, dy, log_w, log_h, objectness, class_id)."""
    out = np.zeros((1, 8400, 85), np.float32)
    out[..., 5:] = 0.0
    for index, dx, dy, lw, lh, obj, cls in cells:
        out[0, index, :4] = (dx, dy, lw, lh)
        out[0, index, 4] = obj
        out[0, index, 5 + cls] = 0.95
    return out


def test_grid_covers_all_8400_cells_for_three_strides() -> None:
    grid, strides = grid_and_strides(640)
    assert grid.shape == (1, 8400, 2)
    assert strides.shape == (1, 8400, 1)
    assert sorted({int(s) for s in strides.ravel()}) == [8, 16, 32]


def test_a_person_cell_decodes_to_a_box_in_original_pixels() -> None:
    # cell 0 is the top-left stride-8 cell; centre = (0 + 0.5-ish dx) * 8, size = exp(log) * 8
    out = raw_output((0, 0.0, 0.0, float(np.log(5.0)), float(np.log(10.0)), 0.9, 0))
    (found,) = decode_yolox(out, ratio=1.0, score_threshold=0.3, nms_threshold=0.45, size=640)
    assert found.box.width == pytest.approx(40.0, abs=0.5)
    assert found.box.height == pytest.approx(80.0, abs=0.5)
    assert found.confidence == pytest.approx(0.9 * 0.95, abs=0.01)


def test_the_ratio_maps_boxes_back_to_the_original_frame() -> None:
    out = raw_output((0, 0.0, 0.0, float(np.log(5.0)), float(np.log(10.0)), 0.9, 0))
    (found,) = decode_yolox(out, ratio=0.5, score_threshold=0.3, nms_threshold=0.45, size=640)
    assert found.box.width == pytest.approx(80.0, abs=1.0)


def test_other_classes_are_ignored() -> None:
    out = raw_output((0, 0.0, 0.0, 1.0, 2.0, 0.9, 2))  # class 2 is a car
    assert decode_yolox(out, 1.0, score_threshold=0.3, nms_threshold=0.45, size=640) == []


def test_low_scores_are_dropped() -> None:
    out = raw_output((0, 0.0, 0.0, 1.0, 2.0, 0.2, 0))
    assert decode_yolox(out, 1.0, score_threshold=0.3, nms_threshold=0.45, size=640) == []


def test_overlapping_duplicates_are_merged_by_nms() -> None:
    out = raw_output((0, 0.0, 0.0, 1.5, 2.0, 0.9, 0), (1, -1.0, 0.0, 1.5, 2.0, 0.8, 0))
    assert len(decode_yolox(out, 1.0, score_threshold=0.3, nms_threshold=0.45, size=640)) == 1


def test_a_missing_model_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(ModelError, match="not found"):
        verify_model(tmp_path / "none.onnx")


def test_a_model_with_the_wrong_hash_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "m.onnx"
    path.write_bytes(b"not the model")
    assert hashlib.sha256(b"not the model").hexdigest() != MODEL_SHA256
    with pytest.raises(ModelError, match="hash"):
        verify_model(path)


@pytest.mark.skipif(not MODEL.is_file(), reason="model not downloaded: run tools/fetch_model.py")
def test_the_real_model_runs_and_returns_in_frame_boxes() -> None:
    detector = OnnxruntimeYoloxDetector(MODEL)
    frame = VideoFrame(0, np.full((360, 640, 3), 120, np.uint8), 0.0)
    result = detector.detect(frame)
    assert result.usable is True
    assert detector.last_latency_ms > 0
    for found in result.detections:
        assert 0 <= found.box.x1 <= found.box.x2 <= 640


def test_letterbox_preserves_aspect_and_pads_bottom_right() -> None:
    wide = np.full((360, 640, 3), 50, np.uint8)
    canvas, ratio = letterbox(wide, 640)
    assert canvas.shape == (640, 640, 3)
    assert ratio == pytest.approx(1.0)
    assert int(canvas[0, 0, 0]) == 50
    assert int(canvas[500, 100, 0]) == 114
    detector_for("yolox", MODEL, 0.35, nms_iou=0.5, use_onnxruntime=False) if MODEL.is_file() else None


def test_onnxruntime_detector_with_mock_session(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class FakeInput:
        name = "images"

    class FakeSession:
        def __init__(self, _path: str, providers: list[str]) -> None:
            self.providers = providers
            self.shape: tuple[int, ...] | None = None

        @staticmethod
        def get_inputs() -> list[FakeInput]:
            return [FakeInput()]

        def run(self, _outputs: object, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
            self.shape = feeds["images"].shape
            out = raw_output((0, 0.0, 0.0, 1.5, 2.0, 0.9, 0), (1, 1.0, 0.0, 1.5, 2.0, 0.8, 0))
            return [out]

    fake_path = tmp_path / "stub.onnx"
    fake_path.write_bytes(b"stub")
    monkeypatch.setattr(yolox, "verify_model", lambda _path: None)
    monkeypatch.setattr(yolox.ort, "InferenceSession", FakeSession)
    loose = OnnxruntimeYoloxDetector(fake_path, score_threshold=0.25, nms_threshold=0.99)
    strict = detector_for("yolox", fake_path, 0.25, nms_iou=0.1)
    assert isinstance(strict, OnnxruntimeYoloxDetector)
    frame = VideoFrame(0, np.full((180, 320, 3), 90, np.uint8), 0.0)
    assert len(loose.detect(frame).detections) == 2
    assert len(strict.detect(frame).detections) == 1
    assert strict.last_latency_ms >= 0
    strict.reset()
    assert latency_summary([]) is None
    assert latency_summary([10.0, 20.0, 30.0]) == (20.0, 20.0)
