# Smart Checkout Queue Analytics

[![CI](https://github.com/computer-vision-apps/queue-analytics/actions/workflows/ci.yml/badge.svg)](https://github.com/computer-vision-apps/queue-analytics/actions/workflows/ci.yml)

Upload checkout footage or run sample clips on CPU to measure queue length, joins, side exits, till arrivals, observed dwell percentiles, and Little's law wait estimates.

![Overlay playback on a pixelated real retail queue clip](docs/screenshots/demo-overlay.gif)

*YOLOX-s + ByteTrack running on [`flying_tiger_queue`](docs/dataset-register.md) (RN7, CC BY 3.0) with pixelated heads, hatched green `IN` tracks, gold nearby tracks, queue polygon, and directed till line.*

## What you can do

- **Upload `.mp4` or `.webm` clips** or choose built-in samples and verified demo clips in **Queue setup**.
- **Draw a queue polygon and directed till line** using pointer dragging or keyboard percentage coordinates.
- **Run CPU person detection and multi-object tracking** with OpenCV Zoo YOLOX-s (`onnxruntime`), ByteTrack, SORT, adaptive MOG2, or fixed-reference baselines.
- **Inspect frame-by-frame overlay playback** with hatched green in-queue boxes, ephemeral track IDs, timeline event pins, and an accessible summary table.
- **Monitor dwell and Little's law wait estimates** with configurable confidence, NMS IoU, frame stride, arrival-rate window, stale-stream detection, and aggregate CSV export.
- **Annotate per-second queue counts and events** on real clips and inspect test-split metrics alongside pixelated failure examples.

## Quick start

Hosted public demo: `<add public demo URL after deployment>` (see [deployment guide](docs/deploy.md) for Docker Compose + Caddy or Hugging Face Spaces).

Run locally from a clean clone (reachable only from your own computer at `http://127.0.0.1:8020`):

```powershell
npm ci
python -m venv .venv; .venv\Scripts\python.exe -m pip install --no-deps -r backend/requirements.lock.txt
node tools/run-python.mjs tools/fetch_model.py; npm run samples; npm run build
$env:QUEUE_ANALYTICS_STATIC_DIR = 'dist'; npm run serve
```

In bash, join commands with `&&` and export `QUEUE_ANALYTICS_STATIC_DIR=dist`.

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

Frames are decoded within strict size and duration limits and sampled at your configured `frameStride`. On CPU, YOLOX-s outputs person boxes (class 0 only), and ByteTrack links detections across frames into temporary integer track IDs that never reach SQLite or CSV exports. Each person's foot point `(bottom-center)` must stay past a boundary hysteresis band for two frames before entering or leaving the polygon, and must cross the finite till segment from its approach side to count as reaching the till. When updates settle over your arrival-rate window, the dashboard shows observed dwell (`p50`/`p90`) alongside `W = L / lambda` (Little's law).

## Results

Measured on **2026-11-30 UTC** using `python -m queue_analytics.evaluation.real_benchmark --split test --stride 2` (`evaluation/results/real-results.json`, `AMD64 Family 25 Model 116 Stepping 1`, 16 cores CPU-only, Python 3.13.15, OpenCV 4.14.0) across **5 frozen held-out test clips** (79 sampled seconds):

| Detector + Tracker | Usable s | Queue MAE | Till P / R | Dwell MAE (s) | Wait MAE / Bias (s) | IDF1 (MOT17) | p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Motion + Greedy | 72/79 | 12.05 | 0.50 / 0.18 | 11.68 | 6.9 / -5.8 | 0.032 | 17.9 / 49.4 |
| Motion + ByteTrack | 72/79 | 12.07 | 0.60 / 0.18 | 11.59 | 6.1 / +1.1 | 0.032 | 18.0 / 49.5 |
| Reference + ByteTrack | 0/79 | — | — / 0.00 | — | — / — | — | 100.5 / 222.8 |
| YOLOX + Greedy | 79/79 | 8.10 | 0.86 / 0.71 | 0.30 | 22.7 / +22.7 | 0.378 | 93.3 / 180.8 |
| YOLOX + SORT | 79/79 | 7.88 | 0.93 / 0.76 | 0.16 | 30.3 / +30.3 | 0.404 | 93.5 / 180.7 |
| **YOLOX + ByteTrack** | **79/79** | **7.08** | **0.92 / 0.71** | **0.13** | **41.5 / +41.5** | **0.449** | **93.8 / 180.9** |

See [full real evaluation](evaluation/results/real-results.md) (including [failure screenshots](docs/screenshots/failures/)) and separate [synthetic regression results](evaluation/results/results.md).

## Limitations

- **Oblique occlusion hides rear shoppers:** Shoulder-to-shoulder overlap at eye level raises queue MAE on `minsk_queue_1` to `14.92` even with YOLOX + ByteTrack.
- **Overhead plaza distance:** Small distant walkers fall below 640 px YOLOX detail on `MOT17-04-FRCNN`.
- **Non-steady arrival surges break Little's law:** When arrivals outpace exits, `W = L / lambda` over-predicts observed dwell (`+59.5` s bias on `MOT17-04-FRCNN`).
- **Baseline assumptions:** Fixed reference refuses non-empty initial frames (`0/79` usable seconds), and camera sway causes MOG2 `global_change` drops (`1/7` usable on `tarragona_queue`).
- **Narrow scope:** Crossing the till line indicates till arrival only; payment completion, face recognition, identity persistence, and staff scoring are excluded.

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
