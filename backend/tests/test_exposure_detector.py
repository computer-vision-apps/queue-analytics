import cv2
import numpy as np

from queue_analytics.vision.exposure import ExposureFrozenDetector
from queue_analytics.vision.motion import MotionConfig
from queue_analytics.vision.types import Image, VideoFrame


def _background() -> Image:
    levels = np.tile(np.linspace(55, 175, 160, dtype=np.uint8), (90, 1))
    return np.repeat(levels[:, :, None], 3, axis=2)


# [LEN-02] After rejecting invalid frames, the detector still uses the same empty calibration.
def test_exposure_correction_rejects_obstructions_and_changed_scenes() -> None:
    detector = ExposureFrozenDetector(MotionConfig(warmup_frames=2))
    empty = _background()
    dark = np.full_like(empty, 10)
    dimmed = cv2.convertScaleAbs(empty, alpha=0.6)
    covered = np.full_like(empty, 95)
    assert detector.detect(VideoFrame(0, dark, 0)).reason == "obstructed"
    assert detector.detect(VideoFrame(1, empty, 1)).reason == "calibrating"
    assert detector.detect(VideoFrame(2, empty, 2)).reason == "calibrating"
    assert detector.detect(VideoFrame(3, dark, 3)).reason == "obstructed"
    assert detector.detect(VideoFrame(4, covered, 4)).reason == "global_change"
    extreme = cv2.convertScaleAbs(empty, alpha=0.3)
    assert detector.detect(VideoFrame(5, extreme, 5)).reason == "global_change"
    result = detector.detect(VideoFrame(6, dimmed, 6))
    assert result.usable
    assert result.detections == []
    detector.reset()
    assert detector.detect(VideoFrame(0, dimmed, 0)).reason == "calibrating"


# [MEM-02] The exposure correction leaves a stationary figure visible on the frozen foreground mask.
def test_stationary_foreground_survives_brightening_and_dimming() -> None:
    detector = ExposureFrozenDetector(MotionConfig(warmup_frames=2))
    empty = _background()
    person = empty.copy()
    person[22:65, 70:87] = (32, 63, 177)
    for index in range(2):
        assert not detector.detect(VideoFrame(index, empty, index)).usable
    for index, gain in enumerate((0.6, 0.8, 1.0, 1.2), start=2):
        frame = cv2.convertScaleAbs(person, alpha=gain)
        result = detector.detect(VideoFrame(index, frame, index))
        assert result.usable
        assert len(result.detections) == 1
        assert result.detections[0].box.y2 == 65
