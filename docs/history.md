# Project history (archived synthetic baseline)

*This file archives earlier check logs and synthetic-only notes from before the real-video upgrade.*

## Archived check record (2026-11-18 and 2026-11-27, America/Chicago)

Before real clip benchmarks, uploaded video playback, Kalman SORT/ByteTrack tracking, Little's law wait estimation, and container demo mode were added, verification covered synthetic rendered scenes on Windows 11 (`Python 3.13.15`, `Node 22.13.1`, `npm 10.9.2`, `Edge 157/158`):

- **Synthetic test suites:** Earlier gates (`npm run check -- --e2e`) verified 141 Python unit/API tests, 77 Vitest checks, 5 guard mutations, 0 secret findings, and 9 Edge Playwright scenarios on synthetic clips (`orderly`, `stationary`, `development_exposure`, and locked synthetic lighting-drift fixtures under `evaluation/results/sealed/`).
- **Synthetic detector measurements:** On the synthetic tuning stationary scene (stride 4), frozen MOG2 scored `0.8372` MAE (`3.842` ms p95) vs ONNX YOLOX-s `1.6809` MAE (`188.416` ms p95) because synthetic drawn stick/capsule silhouettes created a synthetic domain gap. Exposure-compensated frozen motion (`exposure_frozen`) recovered 4 observations on `development_exposure` (`20/21` vs `16/21` usable seconds).
- **Lab browser check:** Lighthouse 13.6.0 on a local port measured mobile performance 100, accessibility 100, best practices 96, LCP 765 ms, CLS 0.026 (`docs/lighthouse-lab.json`).
- **Narrator manual spot check (2026-11-27):** Windows Narrator announced polygon coordinate spinbutton labels, vertex add/remove actions, stale status transitions, and clip completion (`"The clip reached its end."`). Physical mobile device checks and independent live-silence speech announcements remained open.
