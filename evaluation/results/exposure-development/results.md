# Gradual exposure drift on a development scene

On November 27, 2026, both variants ran on the same 21-second, 12 fps synthetic MP4 with identical queue geometry, tracker settings, confidence threshold (0.30) and processing stride (one frame). The scripted clip starts empty. Two people join and wait without moving. One disappears inside the queue at 13.08 s and the other reaches the till. The renderer holds the exposure multiplier at 1.00 until 3 s, dims to 0.58 at 9 s, brightens to 1.22 at 17 s and returns to 1.00 on the last frame. The hypothesis was that a robust estimate of the global gain would recover usable readings through the shift while keeping stationary people visible.

| Detector | Queue MAE, people | Usable / scheduled | Joins | Till arrivals | Lost | Observed dwell samples | Processing p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen motion | 0.000 | 16/21 | 2 | 0 | 2 | 0 | 4.518 ms |
| Frozen motion with exposure correction | 0.000 | 20/21 | 2 | 1 | 1 | 1 | 5.840 ms |

Both variants had MAE 0.000 on the 16 shared usable timestamps. Exposure correction also had MAE 0.000 on all four newly usable points. Both variants were calibrating at 0 s. The baseline rejected seconds 16–19 as a global change, which explains why its zero MAE misses the exposure failure. The candidate matched both joins, the disappearance and the till arrival within the benchmark's 1.5 s event matching window. The baseline matched both joins and the disappearance, added an extra LOST and missed the till arrival.

| Clip second | Scripted queue length | Frozen motion | With exposure correction |
| ---: | ---: | ---: | ---: |
| 0 | 0 | Calibrating | Calibrating |
| 1 | 0 | 0 | 0 |
| 2–5 | 1 | 1 | 1 |
| 6–13 | 2 | 2 | 2 |
| 14–15 | 1 | 1 | 1 |
| 16 | 1 | Global change | 1 |
| 17–19 | 0 | Global change | 0 |
| 20 | 0 | 0 | 0 |

The sole eligible dwell sample was 14.583 s, so both the median and p90 equal 14.583 s. Its absolute error against the matched scripted interval was 0.000 s. The lost person contributed no dwell. A till arrival means the observed track crossed the directed line from its queue approach side. Checkout completion requires separate evidence.

Processing p95 covers detection, tracking and counting on a 16-logical-core AMD CPU in Windows 11 with Python 3.13.15, OpenCV 4.14.0 and NumPy 2.5.4. It excludes decoding, preview encoding, database writes and browser rendering. The correction assumes a static camera, an empty calibration and broadly uniform exposure. Local shadows, clipping, overlap and a crowded calibration are outside this comparison. The prior sealed exposure result remains 1.125 MAE over 8/17 usable observations. A new sealed scene would be needed to estimate generalization. [Per-timestamp JSON and source hashes](results.json) · [Historical sealed result](../sealed/results.md).

```powershell
npm.cmd run samples
node tools/run-python.mjs -m queue_analytics.evaluation.experiments --only development_exposure --detectors frozen exposure_frozen --out evaluation/results/exposure-development
```
