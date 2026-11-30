"""SORT tracker: 8-D Kalman filter over [cx, cy, aspect_ratio, height] with Hungarian IoU assignment.

IDs are ephemeral per stream and strictly monotonic across resets. Shares Kalman state and assignment
helpers with byte_tracker.py.
"""

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import linear_sum_assignment  # type: ignore[import-untyped]

from queue_analytics.vision.tracker import TrackerConfig, iou
from queue_analytics.vision.types import Box, Detection, Track

FloatArray = NDArray[np.float64]

_MIN_ASPECT = 0.05
_MIN_HEIGHT = 1.0
_I8: FloatArray = np.eye(8, dtype=np.float64)

_F: FloatArray = np.eye(8, dtype=np.float64)
for _i in range(4):
    _F[_i, _i + 4] = 1.0

_H: FloatArray = np.eye(4, 8, dtype=np.float64)

_R: FloatArray = np.eye(4, dtype=np.float64)
_R[2:, 2:] *= 10.0

_Q: FloatArray = np.eye(8, dtype=np.float64)
_Q[4:, 4:] *= 0.01
_Q[6:, 6:] *= 0.01

_P0: FloatArray = np.eye(8, dtype=np.float64) * 10.0
_P0[4:, 4:] *= 100.0


def box_to_z(box: Box) -> FloatArray:
    """Convert Box to [cx, cy, aspect_ratio, height] column vector."""
    height = max(box.height, _MIN_HEIGHT)
    aspect = max(box.width / height, _MIN_ASPECT)
    return np.array([[box.center.x], [box.center.y], [aspect], [height]], dtype=np.float64)


def state_to_box(state: FloatArray) -> Box:
    """Convert Kalman state vector back to a clamped Box."""
    aspect = max(float(state[2, 0]), _MIN_ASPECT)
    height = max(float(state[3, 0]), _MIN_HEIGHT)
    width = aspect * height
    cx = float(state[0, 0])
    cy = float(state[1, 0])
    return Box(cx - width / 2.0, cy - height / 2.0, cx + width / 2.0, cy + height / 2.0)


class KalmanTrack:
    """Single object state with linear constant-velocity Kalman dynamics."""

    def __init__(self, track_id: int, detection: Detection) -> None:
        self.track_id = track_id
        self.x: FloatArray = np.zeros((8, 1), dtype=np.float64)
        self.x[:4] = box_to_z(detection.box)
        self.P: FloatArray = _P0.copy()
        self.confidence = detection.confidence
        self.hits = 1
        self.missed = 0

    def predict(self) -> Box:
        if self.x[2, 0] + self.x[6, 0] <= _MIN_ASPECT:
            self.x[6, 0] = 0.0
        if self.x[3, 0] + self.x[7, 0] <= _MIN_HEIGHT:
            self.x[7, 0] = 0.0
        self.x = _F @ self.x
        self.P = _F @ self.P @ _F.T + _Q
        self.missed += 1
        return state_to_box(self.x)

    def box(self) -> Box:
        return state_to_box(self.x)

    def apply(self, detection: Detection) -> None:
        z = box_to_z(detection.box)
        innovation = z - _H @ self.x
        s = _H @ self.P @ _H.T + _R
        kalman_gain = np.linalg.solve(s.T, _H @ self.P).T
        self.x += kalman_gain @ innovation
        self.P = (_I8 - kalman_gain @ _H) @ self.P
        self.confidence = detection.confidence
        self.hits += 1
        self.missed = 0


def hungarian_assign(
    tracks: Sequence[KalmanTrack], detections: Sequence[Detection], iou_threshold: float
) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """Solve optimal track-to-detection assignment gated by IoU."""
    if not tracks or not detections:
        return [], list(range(len(tracks))), list(range(len(detections)))
    matrix = np.zeros((len(tracks), len(detections)), dtype=np.float64)
    predicted = [track.box() for track in tracks]
    for r, track_box in enumerate(predicted):
        for c, detection in enumerate(detections):
            matrix[r, c] = iou(track_box, detection.box)
    rows, cols = linear_sum_assignment(-matrix)
    matched_t: set[int] = set()
    matched_d: set[int] = set()
    matches: list[tuple[int, int]] = []
    for r, c in zip(rows.tolist(), cols.tolist(), strict=True):
        score = float(matrix[r, c])
        if score >= iou_threshold and score > 0.0:
            matches.append((r, c))
            matched_t.add(r)
            matched_d.add(c)
    unmatched_t = [i for i in range(len(tracks)) if i not in matched_t]
    unmatched_d = [i for i in range(len(detections)) if i not in matched_d]
    return matches, unmatched_t, unmatched_d


class SortTracker:
    def __init__(self, config: TrackerConfig | None = None) -> None:
        self._config = config or TrackerConfig(iou_threshold=0.20, max_age=8, min_hits=2)
        self._tracks: list[KalmanTrack] = []
        self._next_id = 1

    @property
    def next_id(self) -> int:
        return self._next_id

    def seed_next_id(self, next_id: int) -> None:
        self._next_id = max(self._next_id, next_id)

    def reset(self) -> None:
        self._tracks.clear()

    def update(self, detections: list[Detection]) -> list[Track]:
        for track in self._tracks:
            track.predict()
        matches, _unmatched_t, unmatched_d = hungarian_assign(
            self._tracks, detections, self._config.iou_threshold
        )
        for track_idx, det_idx in matches:
            self._tracks[track_idx].apply(detections[det_idx])
        self._tracks = [track for track in self._tracks if track.missed <= self._config.max_age]
        for det_idx in unmatched_d:
            self._tracks.append(KalmanTrack(self._next_id, detections[det_idx]))
            self._next_id += 1
        return [
            Track(track.track_id, track.box(), track.confidence, track.hits)
            for track in self._tracks
            if track.missed == 0 and track.hits >= self._config.min_hits
        ]
