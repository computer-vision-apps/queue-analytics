# Queue Analytics measured evaluation

CPU: AMD64 Family 25 Model 116 Stepping 1, AuthenticAMD (16 logical cores). Python 3.13.15, OpenCV 4.14.0.
Measurement UTC: 2026-11-18T14:08:09+00:00. No GPU used.

Length MAE uses usable one-second points. Detection uses approximate scripted boxes at IoU 0.30.
Processing time covers detection, tracking and queue decisions. It excludes decode, display and SQL.

## Tuning

| Scene | Variant | Queue MAE | Usable / sampled | Precision | Recall | ID switches / fragments | p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| stationary | motion | 1.217 | 46/47 | 0.789 | 0.350 | 4 / 4 | 4.298 |
| stationary | raw membership | 0.739 | 46/47 | 0.993 | 0.575 | 2 / 3 | 3.868 |
| stationary | ROI shifted 3% | 0.783 | 46/47 | 0.993 | 0.575 | 2 / 3 | 3.721 |
| stationary | ROI shrunk 10% | 1.630 | 46/47 | 0.993 | 0.575 | 2 / 3 | 4.388 |
| stationary | score at least .75 | 1.652 | 46/47 | 1.000 | 0.041 | 5 / 18 | 3.490 |
| stationary | frozen stride 4 | 0.837 | 43/47 | 0.985 | 0.565 | 2 / 1 | 3.842 |
| stationary | YOLOX stride 4 | 1.681 | 47/47 | 1.000 | 0.012 | 0 / 0 | 188.416 |

