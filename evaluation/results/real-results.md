# Real Test-Split Evaluation

CPU: AMD64 Family 25 Model 116 Stepping 1, AuthenticAMD (16 logical cores). Python 3.13.15, OpenCV 4.14.0.
Measurement UTC: 2026-11-30T06:56:44+00:00. Frozen test split from `evaluation/real_truth.json`.

## Detector by Tracker Summary (Test Split)

| Detector | Tracker | Usable s | Queue MAE | Join P/R | Leave P/R | Till P/R | Dwell MAE | Wait MAE/Bias | IDF1 (MOT17) | p50/p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| motion | greedy | 72/79 | 12.050 | 0.500/0.389 | 0.000/0.000 | 0.500/0.176 | 11.678 | 6.920/-5.770 | 0.032 | 17.9/49.4 |
| motion | sort | 72/79 | 12.097 | 0.571/0.222 | 0.000/0.000 | 0.600/0.176 | 11.589 | 8.927/-1.740 | 0.031 | 18.0/49.5 |
| motion | bytetrack | 72/79 | 12.074 | 0.571/0.222 | 0.000/0.000 | 0.600/0.176 | 11.589 | 6.127/1.060 | 0.032 | 18.0/49.5 |
| reference | greedy | 0/79 | - | -/0.000 | -/0.000 | -/0.000 | - | -/- | 0.000 | 100.5/222.8 |
| reference | sort | 0/79 | - | -/0.000 | -/0.000 | -/0.000 | - | -/- | 0.000 | 100.5/222.9 |
| reference | bytetrack | 0/79 | - | -/0.000 | -/0.000 | -/0.000 | - | -/- | 0.000 | 100.5/222.8 |
| yolox | greedy | 79/79 | 8.103 | 0.276/0.444 | 0.032/0.143 | 0.857/0.706 | 0.300 | 22.678/22.678 | 0.378 | 93.3/180.8 |
| yolox | sort | 79/79 | 7.877 | 0.444/0.444 | 0.038/0.143 | 0.929/0.765 | 0.158 | 30.320/30.320 | 0.404 | 93.5/180.7 |
| yolox | bytetrack | 79/79 | 7.076 | 0.320/0.444 | 0.075/0.429 | 0.923/0.706 | 0.133 | 41.475/41.475 | 0.449 | 93.8/180.9 |

## Per-Clip Results

| Clip | Combination | Usable s | Queue MAE | Dwell MAE | Wait MAE | IDF1 | p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| MOT17-02-FRCNN | motion + greedy | 20/20 | 6.850 | - | 4.200 | 0.003 | 11.4 |
| MOT17-02-FRCNN | motion + sort | 20/20 | 7.000 | - | - | 0.003 | 11.5 |
| MOT17-02-FRCNN | motion + bytetrack | 20/20 | 7.000 | - | - | 0.003 | 11.5 |
| MOT17-02-FRCNN | reference + greedy | 0/20 | - | - | - | 0.000 | 136.0 |
| MOT17-02-FRCNN | reference + sort | 0/20 | - | - | - | 0.000 | 136.0 |
| MOT17-02-FRCNN | reference + bytetrack | 0/20 | - | - | - | 0.000 | 136.0 |
| MOT17-02-FRCNN | yolox + greedy | 20/20 | 1.500 | 0.300 | 14.375 | 0.289 | 125.4 |
| MOT17-02-FRCNN | yolox + sort | 20/20 | 1.450 | 0.158 | 25.100 | 0.312 | 125.4 |
| MOT17-02-FRCNN | yolox + bytetrack | 20/20 | 1.750 | 0.133 | 23.450 | 0.336 | 126.0 |
| MOT17-04-FRCNN | motion + greedy | 35/35 | 14.800 | 11.678 | 9.640 | 0.060 | 13.8 |
| MOT17-04-FRCNN | motion + sort | 35/35 | 14.886 | 11.589 | 8.927 | 0.059 | 14.3 |
| MOT17-04-FRCNN | motion + bytetrack | 35/35 | 14.771 | 11.589 | 6.127 | 0.061 | 14.0 |
| MOT17-04-FRCNN | reference + greedy | 0/35 | - | - | - | 0.000 | 222.9 |
| MOT17-04-FRCNN | reference + sort | 0/35 | - | - | - | 0.000 | 222.9 |
| MOT17-04-FRCNN | reference + bytetrack | 0/35 | - | - | - | 0.000 | 222.8 |
| MOT17-04-FRCNN | yolox + greedy | 35/35 | 9.629 | - | 30.980 | 0.467 | 180.8 |
| MOT17-04-FRCNN | yolox + sort | 35/35 | 9.286 | - | 35.540 | 0.496 | 180.7 |
| MOT17-04-FRCNN | yolox + bytetrack | 35/35 | 7.314 | - | 59.500 | 0.562 | 180.9 |
| flying_tiger_queue | motion + greedy | 5/5 | 10.600 | - | - | - | 49.4 |
| flying_tiger_queue | motion + sort | 5/5 | 10.600 | - | - | - | 49.5 |
| flying_tiger_queue | motion + bytetrack | 5/5 | 10.600 | - | - | - | 49.5 |
| flying_tiger_queue | reference + greedy | 0/5 | - | - | - | - | 204.5 |
| flying_tiger_queue | reference + sort | 0/5 | - | - | - | - | 204.5 |
| flying_tiger_queue | reference + bytetrack | 0/5 | - | - | - | - | 204.5 |
| flying_tiger_queue | yolox + greedy | 5/5 | 8.600 | - | - | - | 139.4 |
| flying_tiger_queue | yolox + sort | 5/5 | 8.600 | - | - | - | 140.0 |
| flying_tiger_queue | yolox + bytetrack | 5/5 | 7.400 | - | - | - | 140.1 |
| tarragona_queue | motion + greedy | 1/7 | 10.000 | - | - | - | 23.7 |
| tarragona_queue | motion + sort | 1/7 | 10.000 | - | - | - | 23.7 |
| tarragona_queue | motion + bytetrack | 1/7 | 10.000 | - | - | - | 23.7 |
| tarragona_queue | reference + greedy | 0/7 | - | - | - | - | 123.7 |
| tarragona_queue | reference + sort | 0/7 | - | - | - | - | 123.7 |
| tarragona_queue | reference + bytetrack | 0/7 | - | - | - | - | 123.7 |
| tarragona_queue | yolox + greedy | 7/7 | 4.286 | - | - | - | 94.0 |
| tarragona_queue | yolox + sort | 7/7 | 3.714 | - | - | - | 94.2 |
| tarragona_queue | yolox + bytetrack | 7/7 | 4.000 | - | - | - | 94.3 |
| minsk_queue_1 | motion + greedy | 11/12 | 18.000 | - | - | - | 11.8 |
| minsk_queue_1 | motion + sort | 11/12 | 18.000 | - | - | - | 11.9 |
| minsk_queue_1 | motion + bytetrack | 11/12 | 18.000 | - | - | - | 11.9 |
| minsk_queue_1 | reference + greedy | 0/12 | - | - | - | - | 121.5 |
| minsk_queue_1 | reference + sort | 0/12 | - | - | - | - | 121.5 |
| minsk_queue_1 | reference + bytetrack | 0/12 | - | - | - | - | 121.5 |
| minsk_queue_1 | yolox + greedy | 12/12 | 16.500 | - | - | - | 94.9 |
| minsk_queue_1 | yolox + sort | 12/12 | 16.333 | - | - | - | 95.0 |
| minsk_queue_1 | yolox + bytetrack | 12/12 | 14.917 | - | - | - | 95.5 |

## Failure Gallery (pixelated-head real frames)

| Case | Image | Clip | Mode | Why it fails | Metric note |
| --- | --- | --- | --- | --- | --- |
| Occupied calibration frame | `docs/screenshots/failures/reference_non_empty_reject.jpg` | `tarragona_queue` | `reference + bytetrack` | `ReferenceDetector` refuses background learning when people stand inside frame 0 | Usable seconds: 0/79 (`non_empty_calibration`) |
| Handheld sway in MOG2 | `docs/screenshots/failures/motion_global_sway.jpg` | `tarragona_queue` | `motion + bytetrack` | Camera movement creates >30% foreground pixels (`global_change`) | Usable seconds under motion: 1/7 |
| Dense shoulder occlusion | `docs/screenshots/failures/yolox_dense_occlusion.jpg` | `minsk_queue_1` | `yolox + bytetrack` | Shoulder-to-shoulder overlap at oblique eye-level hides rear queue members | `minsk_queue_1` Queue MAE: 14.92 people |
| Distant plaza scale & non-steady rush | `docs/screenshots/failures/yolox_plaza_scale_miss.jpg` | `MOT17-04-FRCNN` | `yolox + bytetrack` | Overhead scale misses small distant pedestrians; arrival surge inflates `W = L / lambda` | `MOT17-04-FRCNN` IDF1: 0.562, Wait bias: +59.5 s |

