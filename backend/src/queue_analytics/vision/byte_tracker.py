"""ByteTrack-style two-pass tracker reusing Kalman state and Hungarian IoU assignment.

Pass 1 associates all active tracks with high-confidence detections. Pass 2 recovers unmatched active tracks
against low-confidence detections without initiating new tracks from low-confidence noise.
"""

from queue_analytics.vision.sort_tracker import KalmanTrack, hungarian_assign
from queue_analytics.vision.tracker import TrackerConfig
from queue_analytics.vision.types import Detection, Track

DEFAULT_LOW_THRESHOLD = 0.10


class ByteTracker:
    def __init__(
        self,
        config: TrackerConfig | None = None,
        *,
        high_threshold: float = 0.30,
        low_threshold: float = DEFAULT_LOW_THRESHOLD,
        second_iou_threshold: float = 0.35,
    ) -> None:
        if not 0.0 <= low_threshold <= high_threshold <= 1.0 or not 0.0 <= second_iou_threshold <= 1.0:
            raise ValueError("invalid ByteTracker threshold configuration")
        self._config = config or TrackerConfig(iou_threshold=0.20, max_age=12, min_hits=2)
        self._high_threshold = high_threshold
        self.low_threshold = low_threshold
        self._second_iou = second_iou_threshold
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
        high = [d for d in detections if d.confidence >= self._high_threshold]
        low = [d for d in detections if self.low_threshold <= d.confidence < self._high_threshold]
        for track in self._tracks:
            track.predict()

        matches_hi, unmatched_t1, unmatched_d1 = hungarian_assign(
            self._tracks, high, self._config.iou_threshold
        )
        for track_idx, det_idx in matches_hi:
            self._tracks[track_idx].apply(high[det_idx])

        # Second pass checks confirmed/recent unmatched tracks against low-score detections.
        candidates = [
            self._tracks[idx]
            for idx in unmatched_t1
            if self._tracks[idx].hits >= self._config.min_hits or self._tracks[idx].missed == 1
        ]
        matches_lo, _, _ = hungarian_assign(candidates, low, self._second_iou)
        for cand_idx, det_idx in matches_lo:
            candidates[cand_idx].apply(low[det_idx])

        self._tracks = [track for track in self._tracks if track.missed <= self._config.max_age]
        for det_idx in unmatched_d1:
            self._tracks.append(KalmanTrack(self._next_id, high[det_idx]))
            self._next_id += 1

        return [
            Track(track.track_id, track.box(), track.confidence, track.hits)
            for track in self._tracks
            if track.missed == 0 and track.hits >= self._config.min_hits
        ]
