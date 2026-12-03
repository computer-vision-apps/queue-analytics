# Debug this failure: rear-row occlusion and transient Little's law bias

## Symptoms observed on held-out test clips

When running `python -m queue_analytics.evaluation.real_benchmark --split test --stride 2` with the default **YOLOX + ByteTrack** configuration (`evaluation/results/real-results.json` and `evaluation/results/real-results.md`), two real-world failures stand out:

1. **Missed rear-row people in `minsk_queue_1`:**
   - Ground truth shows roughly `25–30` people queued tightly along the fence.
   - Counter output measures **`14.92` Queue MAE** (example frame rendered at [`docs/screenshots/failures/yolox_dense_occlusion.jpg`](../docs/screenshots/failures/yolox_dense_occlusion.jpg)).
2. **Large positive bias in `W = L / lambda` on `MOT17-04-FRCNN`:**
   - Counter outputs an **`+37.4` s Entry Wait Bias** (`+59.5` s retrospective exit-time bias, `7.31` Queue MAE, IDF1 `0.562`; explanatory schematic rendered at [`docs/screenshots/failures/scale_and_surge_diagram.jpg`](../docs/screenshots/failures/scale_and_surge_diagram.jpg)), even though individual pedestrians cross the plaza ROI in far fewer seconds.

## Where to inspect

- Per-clip and combined measurements: [`evaluation/results/real-results.json`](../evaluation/results/real-results.json)
- Test-split annotations and polygons: [`evaluation/real_truth.json`](../evaluation/real_truth.json)
- YOLOX preprocessing and NMS filtering: [`backend/src/queue_analytics/vision/yolox.py`](../backend/src/queue_analytics/vision/yolox.py)
- ByteTrack score thresholds and matching gates: [`backend/src/queue_analytics/vision/byte_tracker.py`](../backend/src/queue_analytics/vision/byte_tracker.py) and [`backend/src/queue_analytics/vision/pipeline.py`](../backend/src/queue_analytics/vision/pipeline.py)
- Little's law implementation: [`estimate_wait`](../backend/src/queue_analytics/domain/summary.py)

## Questions to investigate (answer in your own engineering notes)

1. For `minsk_queue_1`, is the dominant error happening **inside** `yolox.py` (pre-NMS confidence, NMS IoU `0.45` merging overlapping boxes, or 640x640 downscaling), **inside** `byte_tracker.py` (track initialization requiring `min_hits=2`), or **inside** `domain/engine.py` (foot points drifting outside the drawn polygon)? Design and run an isolated ablation to isolate which stage accounts for most of the `14.92` missing counts.
2. For `MOT17-04-FRCNN`, inspect the per-second predicted `ENTERED_QUEUE` timestamps, queue lengths `L`, and truth `REACHED_SERVICE` dwell values in `real_benchmark.py`. Why does a sudden crowd influx inside the polygon cause `W = L / lambda` to overshoot (`+37.4` s at entry time, `+59.5` s at exit time) even when `lambda` is computed cleanly over `window_seconds = 60.0`? What queue-level invariant fails on `MOT17-04-FRCNN`, and how would you detect or reject non-steady intervals without cheating on the held-out test labels?
