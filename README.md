# Smart Checkout Queue Analytics

Draw a queue area and a directed till line on a synthetic clip. Follow estimated queue length, joins, departures and completed observed dwell, then compare the run with scripted truth.

![Edge screenshot of the orderly run](docs/screenshots/monitor.png)

| Item | Value |
| --- | --- |
| Project | CV-02 in the [Computer Vision Apps](https://github.com/computer-vision-apps) series |
| Status | Built and checked locally for synthetic clips. Not production-ready. |
| Version | 0.1.0 |
| Platform | Windows 11, Python 3.13, Node 22.12 or newer, Edge tested |
| Delivery | Local web app from source. No hosted release. |
| CI | [![CI](https://github.com/computer-vision-apps/queue-analytics/actions/workflows/ci.yml/badge.svg)](https://github.com/computer-vision-apps/queue-analytics/actions/workflows/ci.yml) |

The editor supports dragging and keyboard coordinate entry. Each run preserves its starting configuration. The monitor shows freshness, confidence and time. History pairs a chart with a table and aggregate CSV. Evaluation provides split-aware benchmarks and independent annotation revisions. A directed till crossing establishes arrival at the till. Dwell covers observed joins that reach the till.

Planned work is described in the [next engineering milestone](docs/architecture.md#next-engineering-milestone).

## Get started

```powershell
npm.cmd ci
python -m venv .venv
.venv\Scripts\python.exe -m pip install --no-deps -r backend/requirements.lock.txt
npm.cmd run samples
npm.cmd run build
$env:QUEUE_ANALYTICS_STATIC_DIR = 'dist'
npm.cmd run serve
```

Open `http://127.0.0.1:8020`. In **Queue setup** name an **Orderly checkout** queue, save and choose **Start counting**. For development run `npm.cmd run api` and `npm.cmd run dev` in separate terminals. See [.env.example](.env.example). The app reads environment variables.

For the exposure comparison, select **Gradual exposure drift** and run it with **Frozen motion** and **Frozen motion with exposure correction** using the default geometry. Compare the history and events for both runs. [Development measurements](evaluation/results/exposure-development/results.md).

## Checks and CI

| Check | Command |
| --- | --- |
| Local quality gates | `npm.cmd run check -- --e2e` after samples |
| One scenario | `npm.cmd run test -- -t OV-03` |
| Built browser workflows | `npm.cmd run test:e2e` after samples and build |
| CPU comparison | `node tools/run-python.mjs -m queue_analytics.evaluation.experiments --sweeps` |
| PR or push to main | SHA-pinned [workflow](.github/workflows/ci.yml) on GitHub Actions; first run on `main` passed on 2026-11-29 |

Tests start from the [scenario catalogue](docs/test-scenarios.md). See the [guide](docs/guide.md), [architecture and dated checks](docs/architecture.md), [dataset register](docs/dataset-register.md), [model card](docs/model-card.md), [learning notes](docs/learning.md) and [measured results](evaluation/results/results.md).

```text
backend/src/queue_analytics/  queue domain, vision, SQLite, API and synthetic experiments
src/, public/                React and the validated single content model
tests/, backend/tests/      browser, integration, domain and evidence checks
evaluation/results/, docs/   measurements, guide and screenshots
```

## Limits and notices

The narrow synthetic domain cannot establish real footage accuracy. Frozen motion assumes a static viewpoint and empty warmup. Overlap, noise and stationary actors still affect the estimate. Narrator verified geometry and several status announcements. Speech during a silent connection and physical device checks remain open. [QA observations](docs/test-scenarios.md#running-app-qa-on-2026-11-27).

All clips are authored and generated locally. The optional YOLOX-s model comes from OpenCV Zoo under Apache-2.0. Runtime and tooling versions are in the dependency locks. No application licence has been chosen yet, so the code may not be reused.
