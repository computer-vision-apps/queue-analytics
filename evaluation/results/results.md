# Queue Analytics measured evaluation

CPU: AMD64 Family 25 Model 116 Stepping 1, AuthenticAMD (16 logical cores). Python 3.13.15, OpenCV 4.14.0.
Measurement UTC: 2026-11-18T07:19:17+00:00. No GPU used.

Length MAE is over usable one-second points. Box matches use approximate scripted boxes at IoU 0.30.
Processing time covers detection, tracking and queue decisions. It excludes decode, display and SQL.

## Tuning

| Scene | Variant | Queue MAE | Usable / sampled | Precision | Recall | ID switches / fragments | p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| orderly | motion | 0.000 | 14/15 | 0.980 | 1.000 | 0 / 0 | 3.652 |
| orderly | reference | 0.000 | 14/15 | 0.980 | 1.000 | 0 / 0 | 6.568 |
| orderly | frozen | 0.000 | 14/15 | 0.980 | 1.000 | 0 / 0 | 3.596 |
| orderly | raw membership | 0.000 | 14/15 | 0.980 | 1.000 | 0 / 0 | 3.724 |
| orderly | ROI shifted 3% | 0.143 | 14/15 | 0.980 | 1.000 | 0 / 0 | 3.738 |
| orderly | ROI shrunk 10% | 0.143 | 14/15 | 0.980 | 1.000 | 0 / 0 | 3.617 |
| orderly | score at least .75 | 0.500 | 14/15 | 1.000 | 0.233 | 4 / 21 | 3.649 |
| stationary | motion | 1.217 | 46/47 | 0.789 | 0.350 | 4 / 4 | 3.649 |
| stationary | reference | 0.739 | 46/47 | 0.991 | 0.573 | 2 / 4 | 9.148 |
| stationary | frozen | 0.739 | 46/47 | 0.993 | 0.575 | 2 / 3 | 4.766 |
| stationary | raw membership | 0.739 | 46/47 | 0.993 | 0.575 | 2 / 3 | 3.649 |
| stationary | ROI shifted 3% | 0.783 | 46/47 | 0.993 | 0.575 | 2 / 3 | 3.724 |
| stationary | ROI shrunk 10% | 1.630 | 46/47 | 0.993 | 0.575 | 2 / 3 | 4.006 |
| stationary | score at least .75 | 1.652 | 46/47 | 1.000 | 0.041 | 5 / 18 | 3.982 |

## Held-out

| Scene | Variant | Queue MAE | Usable / sampled | Precision | Recall | ID switches / fragments | p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| side_exit | motion | 0.000 | 13/14 | 1.000 | 1.000 | 0 / 0 | 3.978 |
| side_exit | reference | 0.077 | 13/14 | 1.000 | 1.000 | 0 / 0 | 9.799 |
| side_exit | frozen | 0.000 | 13/14 | 1.000 | 1.000 | 0 / 0 | 4.130 |
| side_exit | raw membership | 0.000 | 13/14 | 1.000 | 1.000 | 0 / 0 | 3.974 |
| side_exit | ROI shifted 3% | 0.077 | 13/14 | 1.000 | 1.000 | 0 / 0 | 4.116 |
| side_exit | ROI shrunk 10% | 0.077 | 13/14 | 1.000 | 1.000 | 0 / 0 | 3.445 |
| side_exit | score at least .75 | 0.231 | 13/14 | 1.000 | 0.275 | 2 / 19 | 4.262 |
| walk_past | motion | 0.000 | 12/13 | 1.000 | 1.000 | 0 / 0 | 3.889 |
| walk_past | reference | 0.000 | 12/13 | 1.000 | 1.000 | 0 / 0 | 6.478 |
| walk_past | frozen | 0.000 | 12/13 | 1.000 | 1.000 | 0 / 0 | 3.547 |
| walk_past | raw membership | 0.000 | 12/13 | 1.000 | 1.000 | 0 / 0 | 3.314 |
| walk_past | ROI shifted 3% | 0.000 | 12/13 | 1.000 | 1.000 | 0 / 0 | 3.435 |
| walk_past | ROI shrunk 10% | 0.000 | 12/13 | 1.000 | 1.000 | 0 / 0 | 3.745 |
| walk_past | score at least .75 | 0.000 | 12/13 | 1.000 | 0.324 | 0 / 7 | 3.750 |
| dense | motion | 0.667 | 15/16 | 0.986 | 0.600 | 2 / 2 | 3.809 |
| dense | reference | 0.600 | 15/16 | 0.986 | 0.600 | 2 / 2 | 6.964 |
| dense | frozen | 0.667 | 15/16 | 0.986 | 0.600 | 2 / 2 | 3.959 |
| dense | raw membership | 0.600 | 15/16 | 0.986 | 0.600 | 2 / 2 | 3.622 |
| dense | ROI shifted 3% | 0.733 | 15/16 | 0.986 | 0.600 | 2 / 2 | 3.340 |
| dense | ROI shrunk 10% | 0.733 | 15/16 | 0.986 | 0.600 | 2 / 2 | 3.482 |
| dense | score at least .75 | 1.200 | 15/16 | 1.000 | 0.301 | 3 / 18 | 3.525 |
| dim_blur | motion | 0.071 | 14/15 | 0.897 | 0.904 | 0 / 5 | 1.375 |
| dim_blur | reference | 0.071 | 14/15 | 0.289 | 0.287 | 0 / 13 | 1.605 |
| dim_blur | frozen | 0.071 | 14/15 | 0.845 | 0.852 | 0 / 10 | 1.232 |
| dim_blur | raw membership | 0.000 | 14/15 | 0.845 | 0.852 | 0 / 10 | 1.798 |
| dim_blur | ROI shifted 3% | 0.071 | 14/15 | 0.845 | 0.852 | 0 / 10 | 1.270 |
| dim_blur | ROI shrunk 10% | 0.571 | 14/15 | 0.845 | 0.852 | 0 / 10 | 1.359 |
| dim_blur | score at least .75 | 0.071 | 14/15 | 0.845 | 0.852 | 0 / 10 | 1.252 |
| noise | motion | 0.583 | 12/15 | 0.000 | 0.000 | 0 / 0 | 5.630 |
| noise | reference | 0.000 | 1/15 | 0.000 | 0.000 | 0 / 0 | 6.314 |
| noise | frozen | — | 0/15 | — | — | 0 / 0 | 4.556 |
| noise | raw membership | — | 0/15 | — | — | 0 / 0 | 4.722 |
| noise | ROI shifted 3% | — | 0/15 | — | — | 0 / 0 | 4.281 |
| noise | ROI shrunk 10% | — | 0/15 | — | — | 0 / 0 | 4.414 |
| noise | score at least .75 | — | 0/15 | — | — | 0 / 0 | 4.237 |
| covered | motion | 0.000 | 11/15 | 0.988 | 1.000 | 1 / 1 | 3.381 |
| covered | reference | 0.000 | 11/15 | 0.988 | 1.000 | 1 / 1 | 6.698 |
| covered | frozen | 0.000 | 11/15 | 0.988 | 1.000 | 1 / 1 | 3.309 |
| covered | raw membership | 0.000 | 11/15 | 0.988 | 1.000 | 1 / 1 | 3.326 |
| covered | ROI shifted 3% | 0.091 | 11/15 | 0.988 | 1.000 | 1 / 1 | 3.401 |
| covered | ROI shrunk 10% | 0.091 | 11/15 | 0.988 | 1.000 | 1 / 1 | 3.313 |
| covered | score at least .75 | 0.091 | 11/15 | 1.000 | 0.481 | 1 / 14 | 3.347 |
| empty | motion | 0.000 | 7/8 | — | — | 0 / 0 | 3.962 |
| empty | reference | 0.000 | 7/8 | — | — | 0 / 0 | 6.091 |
| empty | frozen | 0.000 | 7/8 | — | — | 0 / 0 | 3.332 |
| empty | raw membership | 0.000 | 7/8 | — | — | 0 / 0 | 3.339 |
| empty | ROI shifted 3% | 0.000 | 7/8 | — | — | 0 / 0 | 3.245 |
| empty | ROI shrunk 10% | 0.000 | 7/8 | — | — | 0 / 0 | 3.817 |
| empty | score at least .75 | 0.000 | 7/8 | — | — | 0 / 0 | 3.683 |
| clip_boundary | motion | 0.333 | 9/10 | 0.969 | 0.864 | 2 / 2 | 3.711 |
| clip_boundary | reference | 0.222 | 9/10 | 0.979 | 0.798 | 2 / 1 | 12.554 |
| clip_boundary | frozen | 0.333 | 9/10 | 0.969 | 0.864 | 2 / 2 | 3.944 |
| clip_boundary | raw membership | 0.444 | 9/10 | 0.969 | 0.864 | 2 / 2 | 3.381 |
| clip_boundary | ROI shifted 3% | 0.333 | 9/10 | 0.969 | 0.864 | 2 / 2 | 3.462 |
| clip_boundary | ROI shrunk 10% | 0.333 | 9/10 | 0.969 | 0.864 | 2 / 2 | 3.766 |
| clip_boundary | score at least .75 | 0.333 | 9/10 | 1.000 | 0.636 | 0 / 11 | 3.641 |

