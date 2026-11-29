"""Pretrained person detector: YOLOX-s (Apache-2.0) from the OpenCV Zoo, run through cv2.dnn.

The weights are an ONNX file, a data-only format, and are refused unless their SHA-256 matches the pinned value.
Source: https://huggingface.co/opencv/object_detection_yolox (object_detection_yolox_2022nov.onnx, 35,858,002 bytes).
"""

import hashlib
from functools import cache
from pathlib import Path

import cv2
import numpy as np

from queue_analytics.vision.types import AnyArray, Box, Detection, FrameDetections, VideoFrame

MODEL_SHA256 = "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"
MODEL_URL = "https://huggingface.co/opencv/object_detection_yolox/resolve/main/object_detection_yolox_2022nov.onnx"
_STRIDES = (8, 16, 32)
_PAD_VALUE = 114
_PERSON_CLASS = 0
_CLASS_OFFSET = 5


class ModelError(RuntimeError):
    """The model file is missing or is not the pinned one."""


def verify_model(path: Path) -> None:
    if not path.is_file():
        raise ModelError("model file not found")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    if digest.hexdigest() != MODEL_SHA256:
        raise ModelError("model file hash does not match the pinned value")


@cache
def grid_and_strides(size: int) -> tuple[AnyArray, AnyArray]:
    grids, strides = [], []
    for stride in _STRIDES:
        cells = size // stride
        x, y = np.meshgrid(np.arange(cells), np.arange(cells))
        grids.append(np.stack((x, y), 2).reshape(1, -1, 2))
        strides.append(np.full((1, cells * cells, 1), stride))
    return np.concatenate(grids, 1).astype(np.float32), np.concatenate(strides, 1).astype(np.float32)


def decode_yolox(
    output: AnyArray, ratio: float, *, score_threshold: float, nms_threshold: float, size: int
) -> list[Detection]:
    """Turn the raw (1, N, 85) output into person boxes in original-frame pixels."""
    grid, strides = grid_and_strides(size)
    rows = output[0].astype(np.float32)
    centre = (rows[:, :2] + grid[0]) * strides[0]
    extent = np.exp(rows[:, 2:4]) * strides[0]
    scores = rows[:, 4] * rows[:, _CLASS_OFFSET + _PERSON_CLASS]
    best_other = rows[:, _CLASS_OFFSET:].argmax(axis=1) != _PERSON_CLASS
    keep = (scores >= score_threshold) & ~best_other
    if not keep.any():
        return []
    boxes = np.concatenate([centre[keep] - extent[keep] / 2, extent[keep]], axis=1) / ratio  # x, y, w, h
    kept_scores = scores[keep]
    chosen = cv2.dnn.NMSBoxes(boxes.tolist(), kept_scores.tolist(), score_threshold, nms_threshold)
    return [
        Detection(Box(float(b[0]), float(b[1]), float(b[0] + b[2]), float(b[1] + b[3])), float(kept_scores[i]))
        for i in np.array(chosen).reshape(-1)
        for b in [boxes[i]]
    ]


class YoloxDetector:
    name = "yolox"

    def __init__(
        self, model_path: Path, *, size: int = 640, score_threshold: float = 0.3, nms_threshold: float = 0.45
    ) -> None:
        verify_model(model_path)
        self._net = cv2.dnn.readNetFromONNX(str(model_path))
        self._size = size
        self._score = score_threshold
        self._nms = nms_threshold

    def reset(self) -> None:
        """The network keeps no per-stream state."""

    def detect(self, frame: VideoFrame) -> FrameDetections:
        height, width = frame.image.shape[:2]
        ratio = min(self._size / height, self._size / width)
        canvas = np.full((self._size, self._size, 3), _PAD_VALUE, np.uint8)
        resized = cv2.resize(frame.image, (int(width * ratio), int(height * ratio)))
        canvas[: resized.shape[0], : resized.shape[1]] = resized
        # YOLOX takes BGR, 0..255, no normalisation: the order OpenCV already uses.
        self._net.setInput(cv2.dnn.blobFromImage(canvas.astype(np.float32)))
        output = self._net.forward(self._net.getUnconnectedOutLayersNames())[0]
        found = decode_yolox(output, ratio, score_threshold=self._score, nms_threshold=self._nms, size=self._size)
        clipped = [
            Detection(Box(max(d.box.x1, 0.0), max(d.box.y1, 0.0), min(d.box.x2, float(width)),
                          min(d.box.y2, float(height))), d.confidence)
            for d in found
        ]  # fmt: skip
        return FrameDetections([d for d in clipped if d.box.area > 0])
