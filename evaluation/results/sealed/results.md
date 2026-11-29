# Queue Analytics measured evaluation

CPU: AMD64 Family 25 Model 116 Stepping 1, AuthenticAMD (16 logical cores). Python 3.13.15, OpenCV 4.14.0.
Measurement UTC: 2026-11-18T14:07:36+00:00. No GPU used.

Length MAE uses usable one-second points. Detection uses approximate scripted boxes at IoU 0.30.
Processing time covers detection, tracking and queue decisions. It excludes decode, display and SQL.

## Sealed

| Scene | Variant | Queue MAE | Usable / sampled | Precision | Recall | ID switches / fragments | p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| sealed_staggered | frozen | 0.444 | 18/19 | 0.995 | 0.771 | 2 / 1 | 4.383 |
| sealed_exposure | frozen | 1.125 | 8/17 | 0.045 | 0.115 | 1 / 2 | 7.119 |
| sealed_interrupted | frozen | 0.400 | 15/18 | 0.973 | 0.651 | 2 / 2 | 3.339 |

