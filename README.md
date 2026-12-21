# Smart Checkout Queue Analytics

[![CI](https://github.com/computer-vision-apps/queue-analytics/actions/workflows/ci.yml/badge.svg)](https://github.com/computer-vision-apps/queue-analytics/actions/workflows/ci.yml)

Upload checkout footage or run sample clips on CPU to measure queue length, joins, side exits, till arrivals, observed dwell percentiles, and wait forecasts when the observed flow supports them.

![Overlay playback on a pixelated real retail queue clip](docs/screenshots/demo-overlay.gif)

*YOLOX-s + ByteTrack running on [`flying_tiger_queue`](docs/dataset-register.md) (RN7, CC BY 3.0) with pixelated heads, hatched green `IN` tracks, gold nearby tracks, queue polygon, and directed till line.*

## What you can do

- **Try demo** runs Orderly checkout from the Monitor with its preset geometry and motion detector. Upload `.mp4` or `.webm` clips and choose other sources in **Queue setup**.
- **Draw a queue polygon and directed till line** using pointer dragging or keyboard percentage coordinates.
- **Run CPU person detection and multi-object tracking** with OpenCV Zoo YOLOX-s (`onnxruntime`), ByteTrack, SORT, adaptive MOG2, or fixed-reference baselines.
- **Inspect frame-by-frame overlay playback** with hatched green in-queue boxes, ephemeral track IDs, timeline event pins, and an accessible summary table.
- **Monitor dwell and Little's law wait estimates** with configurable confidence, NMS IoU, frame stride, arrival-rate window, stale-stream detection, and aggregate CSV export.
- **Annotate per-second queue counts and events** on real clips and inspect test-split metrics alongside pixelated failure examples.

## Quick start

Hosted public demo: not deployed (`QUEUE_ANALYTICS_MODE=demo` setup in [deployment guide](docs/deploy.md)). In demo mode each browser gets its own session: queues, runs, uploads and exports are visible to that visitor only, samples are shared, and uploads stay off unless the operator turns them on.

Run locally from a clean clone (reachable only from your own computer at `http://127.0.0.1:8020`):

```powershell
git clone --branch main https://github.com/computer-vision-apps/queue-analytics.git
cd queue-analytics
npm ci
python -m venv .venv; .venv\Scripts\python.exe -m pip install --no-deps -r backend/requirements.lock.txt
node tools/run-python.mjs tools/fetch_model.py; npm run samples; npm run build
$env:QUEUE_ANALYTICS_STATIC_DIR = 'dist'; npm run serve
```

In bash, join commands with `&&` and export `QUEUE_ANALYTICS_STATIC_DIR=dist`.

Open the Monitor and select **Try demo**. Orderly checkout uses adaptive motion and ByteTrack on the generated synthetic video. The sample command also generates WebM copies for browser playback. Rerun it and restart the local server if your checkout has an older sample catalog. In **Queue setup**, uploaded clips default to YOLOX-s unless you choose another detector. Tracker, confidence, NMS, stride and the forecast window are under **Advanced settings**.

## How it works

```mermaid
flowchart LR
    U["Video upload or catalog"] --> D["Bounded frame decode"]
    D --> X["Detector: YOLOX-s or MOG2"]
    X --> T["Tracker: ByteTrack or SORT"]
    T --> E["Queue geometry and till crossing"]
    E --> S["SQLite aggregates and transitions"]
    T --> O["In-memory overlay timeline"]
    S --> W["React dashboard and CSV export"]
    O --> W
```

Frames are decoded within strict size and duration limits and sampled at your configured `frameStride`. On CPU, YOLOX-s outputs person boxes (class 0 only), and ByteTrack links detections across frames into temporary integer track IDs that never reach SQLite or CSV exports. Each person's foot point `(bottom-center)` must stay past a boundary hysteresis band for two frames before entering or leaving the polygon, and must cross the finite till segment from its approach side to count as reaching the till. Observed dwell (`p50`/`p90`) uses completed tracks. The wait forecast uses queue length and recent observed joins only when at least two joins and two till arrivals support roughly balanced flow. The dashboard explains why forecasts are unavailable.

## Results

On the December 13 held-out rerun, the guarded YOLOX-s + ByteTrack forecast had **24.6 s MAE and +24.6 s bias on 4 of 9 eligible entries**. The guard withheld three unbalanced-flow cases and two low-arrival cases. The earlier run below covered 9 of 9 entries, so the errors describe different sets of cases. The remaining overestimate is substantial. [Full comparison](docs/architecture.md#forecast-verification)

Measured on **2026-12-04 UTC** (`python -m queue_analytics.evaluation.real_benchmark --split test --stride 2`, `truthHash` `ae843e02a1ee`, `AMD64 Family 25 Model 116 Stepping 1`, 16 CPU cores, Python 3.13.15, OpenCV 4.14.0) across **5 held-out test clips**. This historical baseline pools 79 sampled seconds over 1164 frame steps.

| Detector + Tracker | Usable s | Queue MAE | Till P / R | Dwell MAE (s) | Entry Wait MAE / Bias | Retro Wait MAE / Bias | IDF1 (MOT17) | Pooled p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Motion + Greedy | 72/79 | 12.72 | 0.50 / 0.18 | 11.68 | 7.7 / -7.7 (9/9) | 7.2 / -6.2 | 0.045 | 8.0 / 16.7 |
| Motion + ByteTrack | 72/79 | 12.75 | 0.60 / 0.18 | 11.59 | 12.0 / -5.4 (5/9) | 6.1 / +1.1 | 0.046 | 8.2 / 16.7 |
| Reference + ByteTrack | 0/79 | — | — / 0.00 | — | — (0/9) | — | 0.000 | 74.9 / 80.1 |
| YOLOX + Greedy | 79/79 | 8.08 | 1.00 / 0.71 | 0.30 | 22.4 / +22.4 (9/9) | 23.6 / +23.6 | 0.419 | 74.6 / 78.9 |
| YOLOX + SORT | 79/79 | 7.84 | 1.00 / 0.76 | 0.16 | 28.3 / +28.3 (8/9) | 30.9 / +30.9 | 0.447 | 74.7 / 79.1 |
| **YOLOX + ByteTrack** | **79/79** | **6.77** | **1.00 / 0.71** | **0.13** | **38.0 / +38.0 (9/9)** | **43.5 / +43.5** | **0.502** | **75.0 / 79.3** |

> **Timing:** every column above, including pooled latency, comes from the single 2026-12-04 run saved in [`real-results.json`](evaluation/results/real-results.json). An earlier run of the same command on 2026-12-03 measured `156.3 / 249.9` ms for YOLOX + ByteTrack, so treat latency as indicative on this machine rather than as a fixed property of the model.
>
> **Label provenance:** MOT17 sequences use independent human bounding boxes (`IDF1`) plus `QueueEngine`-derived queue events; Wikimedia clips use single-author visual 1 s drafts (`unscored` where event labels are absent); independent human queue review is **pending** (blind templates exportable in-app). See [full real evaluation](evaluation/results/real-results.md), [failure screenshots](docs/screenshots/failures/), and separate [synthetic regression results](evaluation/results/results.md).

## Limitations

- **Oblique occlusion hides rear shoppers:** Shoulder-to-shoulder overlap at eye level raises queue MAE on `minsk_queue_1` to `14.92` even with YOLOX + ByteTrack.
- **Overhead plaza distance:** Small distant walkers fall below 640 px YOLOX detail on `MOT17-04-FRCNN`.
- **Non-steady arrival surges break Little's law:** When arrivals outpace exits, `W = L / lambda` over-predicts observed dwell (`+32.2` s entry-time bias / `+59.5` s retrospective exit-time bias on `MOT17-04-FRCNN`).
- **Pending independent queue-event review:** MOT17 queue events are `QueueEngine`-derived rather than doubly annotated by human reviewers, and Wikimedia clips lack human dwell labels.
- **Demo visitors are anonymous.** Tabs in the same browser profile share a session cookie. Clearing it, 30 minutes of inactivity by default, or the 24-hour session limit ends access. Worker slots, live streams and total upload slots are shared across visitors. The isolation checks used separate Edge profiles on loopback. Hosted operation and multi-user load remain unverified.
- **Baseline assumptions & scope:** Fixed reference rejects occupied frame 0 (`0/79` usable), camera sway drops MOG2 frames (`1/7` on `tarragona_queue`), and till crossing excludes payment, identity, or staff scoring.

## Development, documentation, and credits

```text
backend/src/queue_analytics/   domain geometry/rules, YOLOX/MOG2, ByteTrack/SORT, SQLite store, FastAPI API
src/, public/                  React workspace, canvas overlay player, validated UI messages
tests/, backend/tests/         Vitest + React Testing Library, pytest, mutations, secret scan, Playwright E2E
exercises/                     practice stubs and excluded `@pytest.mark.exercise` suites
docs/, evaluation/             guides, architecture, model card, dataset register, frozen benchmarks
```

- Run the full check gate (lint, types, coverage >=90%, mutation checks, secret scan, and Playwright browser tests): `npm run check -- --e2e`. Source-only repository; no prebuilt binary releases.
- Documentation: [User guide](docs/user-guide.md) · [Architecture](docs/architecture.md) · [Testing guide](docs/testing.md) · [Deploy guide](docs/deploy.md) · [Model card](docs/model-card.md) · [Dataset register](docs/dataset-register.md) · [Recording protocol](docs/recording-protocol.md) · [Learning notes](docs/learning.md) · [History (archived)](docs/history.md)
- License & credits: Code under [MIT License](LICENSE). Pretrained YOLOX-s ONNX from [OpenCV Zoo](https://huggingface.co/opencv/object_detection_yolox) (Apache-2.0). Stock queue footage from Wikimedia Commons (`CC0`, `PD`, `CC BY 3.0`, `CC BY-SA 4.0`) and [MOT17](https://motchallenge.net/data/MOT17/) (`CC BY-NC-SA 3.0`, research evaluation only, never redistributed). See [dataset register](docs/dataset-register.md).
