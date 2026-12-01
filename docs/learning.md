# Learning notes

Seven core mechanisms power queue estimation and tracking. Each note walks through worked numbers alongside the code that runs in production.

```mermaid
flowchart LR
    B["Foot-point anchor"] --> R["Polygon + hysteresis band"]
    R --> E["Join / leave / till rules"]
    K["Kalman predict + update"] --> H["Hungarian matching"]
    H --> BT["ByteTrack 2-pass association"]
    BT --> B
    E --> DW["Observed dwell vs Little's law W = L / lambda"]
```

## 1. Region membership with a hysteresis band

Code: [`domain/region.py`](../backend/src/queue_analytics/domain/region.py) · [`domain/engine.py`](../backend/src/queue_analytics/domain/engine.py)

Ray-casting alone flips between *inside* and *outside* when a shopper's bounding-box bottom edge oscillates by `1–2 px` near a polygon boundary. Adding a symmetric hysteresis band (`band = 0.012` in normalized `[0, 1]` coordinates, about `13 px` at `1080p` width or `9 px` vertically at `720p`) plus a two-frame confirmation streak (`stable_frames = 2`) prevents spurious join/exit flaps.

`region_side(polygon, point, band)` returns:
- `+1` when ray casting places `point` inside the polygon AND distance to every edge exceeds `band`;
- `-1` when outside AND distance to every edge exceeds `band`;
- `0` whenever distance to the nearest polygon edge is `<= band` (the dead-zone).

**Worked example:** Consider unit-square queue ROI `[0.20, 0.80] x [0.30, 0.80]` with `band = 0.012` and `stable_frames = 2`:

| Clip time | Foot point `(x, y)` | Min edge distance | `region_side` | `inside_streak` | `outside_streak` | Engine state & emitted event |
| --- | --- | --- | ---: | ---: | ---: | --- |
| `t = 0.0 s` | `(0.150, 0.500)` | `0.050 > 0.012` | `-1` | `0` | `1` | `seen_outside = True`, `inside = False` |
| `t = 0.5 s` | `(0.205, 0.500)` | `0.005 <= 0.012` | `0` | `0` | `0` | Dead-zone holds prior state (`False`), streak resets |
| `t = 1.0 s` | `(0.220, 0.500)` | `0.020 > 0.012` | `+1` | `1` | `0` | `candidate_at = 1.0`; below `stable_frames=2` |
| `t = 1.5 s` | `(0.230, 0.500)` | `0.030 > 0.012` | `+1` | `2` | `0` | Qualifies! `inside = True`, emits `ENTERED_QUEUE` (`t_join = 1.0`) |
| `t = 2.0 s` | `(0.208, 0.500)` | `0.008 <= 0.012` | `0` | `0` | `0` | Noise back toward edge does NOT trigger departure |

## 2. Why the foot point and not the box center

Code: [`vision/types.py`](../backend/src/queue_analytics/vision/types.py) · [`domain/geometry.py`](../backend/src/queue_analytics/domain/geometry.py)

Camera imagery is a 2D perspective projection of a 3D checkout floor. A person's torso extends upward in image space, while their contact point with the floor stays at `foot = ((x1 + x2) / 2, y2)`. Queue polygons are drawn on the floor plane; using the bounding-box center `((x1 + x2) / 2, (y1 + y2) / 2)` places pedestrians who are standing **below** the polygon edge inside the queue whenever their upper body projects across the floor line, or drops short walkers at the top of the frame.

**Worked example:** On a `640 x 360` camera looking down at `45` degrees (`flying_tiger_queue`), suppose the waiting area spans `y in [0.40, 0.92]` (`144` to `331` px):
- Pedestrian A walks *behind* the barrier on the back sidewalk (`box = [200, 120, 260, 220]`? Wait: behind is higher up in image `y`! For a passerby walking *in front* closest to the camera, `box = [200, 150, 270, 352]`):
  - **Box center:** `y = (150 + 352) / 2 = 251 px -> 251 / 360 = 0.697` -> **inside** `[0.40, 0.92]` -> false join!
  - **Foot point:** `y2 = 352 px -> 352 / 360 = 0.978` -> **outside** `0.92` -> correctly excluded!
- Even steeper oblique views amplify height bias: any two shoppers of height `1.55 m` vs `1.90 m` share similar foot floor coordinates while their centers diverge vertically by ~`17%` of box height.

## 3. Kalman predict and update

Code: [`vision/sort_tracker.py`](../backend/src/queue_analytics/vision/sort_tracker.py)

Between frames, detectors can flicker or drop a box for 1–2 steps. `SortTracker` maintains an 8-dimensional constant-velocity Gaussian belief per track:

`x = [cx, cy, a, h, v_cx, v_cy, v_a, v_h]^T`

where `a = width / height` and `h = height`, updated each frame via:
1. **Predict:** `x_pred = F * x`, `P_pred = F * P * F^T + Q` (uncertainty grows because no measurement has arrived yet).
2. **Update:** When matched to detection `z = [cx_obs, cy_obs, a_obs, h_obs]^T`:
   - Innovation: `y = z - H * x_pred`
   - Kalman gain: `K = P_pred * H^T * (H * P_pred * H^T + R)^{-1}`
   - Posterior mean & covariance: `x_post = x_pred + K * y`, `P_post = (I - K * H) * P_pred`

**Worked numerical step (1D x-axis component with `dt = 1`):**
Suppose at `t = 0`: predicted position `cx = 100.0`, velocity `v_cx = 4.0 px/frame`, so prior prediction at `t = 1` is `cx_pred = 104.0`. Suppose predicted variance is `P_xx = 16.0` (`std = 4 px`) and detector measurement noise variance is `R_xx = 4.0` (`std = 2 px`).
If YOLOX detects the person at `z_cx = 110.0`:
- Scalar Kalman gain: `K = 16.0 / (16.0 + 4.0) = 0.80` (trusts the sharper measurement `4x` more than the noisier motion prior).
- Innovation: `y = 110.0 - 104.0 = +6.0`.
- Posterior mean: `cx_post = 104.0 + 0.80 * 6.0 = 108.8 px`.
- Posterior variance: `P_post = (1 - 0.80) * 16.0 = 3.20` (uncertainty shrinks below both prior and measurement!).

## 4. Hungarian assignment

Code: [`vision/sort_tracker.py`](../backend/src/queue_analytics/vision/sort_tracker.py) · [`vision/tracker.py`](../backend/src/queue_analytics/vision/tracker.py)

When `M` predicted tracks overlap `N` detections inside a crowd, naive greedy matching pairs highest-IoU pairs sequentially regardless of downstream conflicts, causing preventable ID swaps. `SortTracker` builds an `M x N` cost matrix `C[i, j] = 1 - IoU(track_i, det_j)`, solves the globally minimum-cost bipartite matching in `O(max(M, N)^3)` using `scipy.optimize.linear_sum_assignment`, and rejects any pair whose `IoU < iou_threshold` (`0.20`).

**Worked comparison:** Two tracks `T1, T2` and two detections `D1, D2` have IoU matrix:

| Track \ Det | `D1` | `D2` |
| --- | ---: | ---: |
| `T1` | **0.50** | 0.45 |
| `T2` | **0.40** | 0.00 |

- **Greedy matcher:** Picks largest entry `(T1, D1) = 0.50` first, leaving `(T2, D2) = 0.00` (`< 0.20`, rejected!). Result: `1` match (`total IoU = 0.50`), `T2` drops!
- **Hungarian (`linear_sum_assignment` on `1 - IoU`):** Compares `cost(T1->D1, T2->D2) = 0.50 + 1.00 = 1.50` vs `cost(T1->D2, T2->D1) = 0.55 + 0.60 = 1.15`. Picks `(T1 -> D2, T2 -> D1)` (`total IoU = 0.85`, **zero** dropped tracks!).

## 5. ByteTrack two-pass association

Code: [`vision/byte_tracker.py`](../backend/src/queue_analytics/vision/byte_tracker.py) · [`vision/pipeline.py`](../backend/src/queue_analytics/vision/pipeline.py)

Single-threshold trackers (`score >= 0.30`) face a hard tradeoff: lowering the threshold spawns noisy new tracks on shadows/reflections, while keeping `0.30` drops partially occluded shoppers whose confidence temporarily dips to `0.18`. ByteTrack breaks the coupling with two sequential Hungarian passes:
1. **Pass 1 (high scores `>= 0.30`):** Match confirmed and tentative tracks against high-confidence boxes (`IoU >= 0.20`). Unmatched high-score detections may initialize new tracks.
2. **Pass 2 (low scores `[0.15, 0.30)`):** Match ONLY **previously active tracks** left unmatched from Pass 1 against low-score detections (`IoU >= 0.25`). Leftover low-score detections are discarded and **never** start new tracks.

**Worked effect from measured test evaluation (`evaluation/results/real-results.md`):**
Suppose Shopper `#4` stands partially behind `#3` at `t = 5 s` and YOLOX scores `#4` at `0.21` while a poster scores `0.19`:
- SORT drops `#4` (`0.21 < 0.30`), expires the track after `max_age` frames, and assigns a new ID `#19` later (ID switch, lost dwell).
- ByteTrack links active `#4` to the `0.21` box via Pass 2 (`IoU = 0.62 >= 0.25`) while ignoring the poster (`0.19`, unmatched, never initialized). On the held-out test split, switching SORT -> ByteTrack raised MOT17 IDF1 (`0.404 -> 0.449`) and lowered Queue MAE (`7.88 -> 7.08`).

## 6. Little's law and its steady-state assumption

Code: [`domain/summary.py`](../backend/src/queue_analytics/domain/summary.py)

In queueing theory, a stable stationary queue obeys:

`W = L / lambda`

where `L` is the long-run average number in queue, `lambda` is the average arrival rate, and `W` is expected waiting time. `estimate_wait` approximates this at clip time `t` using instantaneous queue length `L` and rolling join rate `lambda` (joins within `[t - window, t]`), hiding the estimate (`wait_seconds = None`) whenever data is `stale`, `elapsed < window` (`insufficient_window`), or `lambda < 0.5 joins/min` (`low_arrival_rate`).

**Worked examples:**
- **Steady checkout flow:** `L = 6` people waiting, `3` people join over the trailing `60 s` window (`lambda = 3 / 60 = 0.05` people/s):
  `W = 6 / 0.05 = 120.0 s` (`2.0 min`).
- **Why bursts break Little's law (`MOT17-04-FRCNN`):** Suppose a crowd of `L = 20` walks into the frame during the last `10 s` before any exits occur, giving `lambda = 4 / 60 = 0.067` people/s while actual walking transit time across the box is only `~12 s`:
  `W = 20 / 0.067 = 300 s`, inflating predicted wait far above reality (measured test bias on `MOT17-04-FRCNN`: **`+59.5 s`**).

## 7. Observed dwell vs predicted wait

Code: [`domain/engine.py`](../backend/src/queue_analytics/domain/engine.py) · [`evaluation/real_benchmark.py`](../backend/src/queue_analytics/evaluation/real_benchmark.py)

Although both are reported in seconds, observed dwell and Little's law answer fundamentally different questions:

| Quantity | How it is computed | Who is included | Real test result (`YOLOX + ByteTrack`) |
| --- | --- | --- | --- |
| **Observed dwell** (`p50` / `p90`) | Actual measured duration `t_till - t_join` for matched crossings | Only **completed** tracks seen **both** entering outside->inside and crossing the directed till segment | **`0.13 s` Dwell MAE** vs ground-truth completed trips |
| **Predicted wait** (Little's law) | Ratio `L / lambda` from current headcount and recent join rate | **All current** queued people (`L`), extrapolated assuming future service matches recent arrivals | **`41.5 s` Wait MAE (`+41.5 s` bias)** on short/non-steady test clips |

Because short clips and slow lines censor people who are still waiting when the video ends (or tracks broken mid-queue), observed dwell stays empty (`—`) until the first shopper completes the full line—whereas Little's law renders immediately once `lambda >= 0.5 joins/min` and warns operators whenever steady-state assumptions fail.
