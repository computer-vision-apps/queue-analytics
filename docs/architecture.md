# Architecture guide

This guide describes the backend modular monolith, browser workspace, API contracts, SQLite schema, design decisions, and operational controls.

## System overview

```mermaid
flowchart LR
    Clip["Catalog clip or streamed upload"] --> Decode["vision/decode.py (bounds + container check)"]
    Decode --> Detect["vision/yolox.py or motion/reference"]
    Detect --> Track["vision/byte_tracker.py or sort_tracker.py"]
    Track --> Domain["domain/engine.py (hysteresis + directed line)"]
    Track --> Overlay["In-memory overlay frames (<=30 min TTL)"]
    Domain --> Store["store/repo.py (SQLite WAL)"]
    Store --> API["FastAPI REST + SSE"]
    Overlay --> API
    API --> UI["React + Canvas workspace"]
```

```mermaid
stateDiagram-v2
    [*] --> RUNNING
    RUNNING --> COMPLETED: final frame
    RUNNING --> STOPPED: operator stop
    RUNNING --> FAILED: clip, model, or CPU limit error
    RUNNING --> INTERRUPTED: server shutdown
    INTERRUPTED --> RUNNING: replay from frame 0
```

## Components and responsibilities

| Module / directory | Responsibility |
| --- | --- |
| [`domain/geometry.py`](../backend/src/queue_analytics/domain/geometry.py), [`region.py`](../backend/src/queue_analytics/domain/region.py), [`engine.py`](../backend/src/queue_analytics/domain/engine.py), [`summary.py`](../backend/src/queue_analytics/domain/summary.py) | Normalized `[0, 1]` geometry, simple polygon & directed-segment validation, foot-point membership hysteresis (`stable_frames=2`), `ENTERED_QUEUE` / `REACHED_SERVICE` / `LEFT_UNSERVED` / `LOST` transitions, observed dwell percentiles, and Little's law wait (`estimate_wait`) |
| [`vision/decode.py`](../backend/src/queue_analytics/vision/decode.py), [`uploads.py`](../backend/src/queue_analytics/vision/uploads.py) | Extension/magic-byte container sniffing, resolution/frame/duration limits, streamed uploads, TTL eviction, and dark fade-in skip (`first_usable_frame`) |
| [`vision/yolox.py`](../backend/src/queue_analytics/vision/yolox.py), [`motion.py`](../backend/src/queue_analytics/vision/motion.py), [`reference.py`](../backend/src/queue_analytics/vision/reference.py), [`exposure.py`](../backend/src/queue_analytics/vision/exposure.py) | CPU `onnxruntime` YOLOX-s person detector (COCO class 0, letterbox, configurable confidence/NMS), adaptive/frozen MOG2 baselines, exposure gain correction, and empty-frame reference guard (`non_empty_calibration`) |
| [`vision/byte_tracker.py`](../backend/src/queue_analytics/vision/byte_tracker.py), [`sort_tracker.py`](../backend/src/queue_analytics/vision/sort_tracker.py), [`tracker.py`](../backend/src/queue_analytics/vision/tracker.py) | ByteTrack two-pass association (default), SORT Kalman `[cx, cy, a, h]` + Hungarian matcher, and greedy IoU baseline (`<=24` h ephemeral track IDs) |
| [`service/runner.py`](../backend/src/queue_analytics/service/runner.py), [`demo_limits.py`](../backend/src/queue_analytics/service/demo_limits.py), [`config.py`](../backend/src/queue_analytics/service/config.py) | Background worker lifecycle, p50/p95 CPU latency ring buffers, ephemeral overlay storage, per-client sliding-window rate limits, global concurrency bounds, and CPU/duration caps |
| [`store/db.py`](../backend/src/queue_analytics/store/db.py), [`repo.py`](../backend/src/queue_analytics/store/repo.py), [`read.py`](../backend/src/queue_analytics/store/read.py), [`backup.py`](../backend/src/queue_analytics/store/backup.py) | SQLite WAL schema migrations, atomic checkpointing, event ID deduplication, append-only annotations, ground-truth second counts, TTL expiry, and backup/restore CLI |
| [`api/`](../backend/src/queue_analytics/api/) & [`evaluation/`](../backend/src/queue_analytics/evaluation/) | FastAPI JSON/SSE/media routes, host/origin/body guard middleware, real test benchmark (`real_benchmark.py`), MOT17 `motmetrics` scoring (`mot_eval.py`), blind template exporter (`blind_export.py`), and cleared failure gallery generator (`failure_gallery.py`) |
| [`src/`](../src/) & [`public/queue-analytics.model.json`](../public/queue-analytics.model.json) | React UI, Zod API validation, aspect-matched `ShapeCanvas`, `<canvas>` + `<video>` `OverlayPlayer`, `RealEvaluationSection`, demo banner, and localization model |

## Data flow

1. **Ingress & setup:** Uploaded `.mp4`/`.webm` clips stream through pre-decode rate/concurrency checks into `UploadStore` (`<= 1800` s TTL), while `first_usable_frame` extracts a preview JPEG without holding raw video permanently.
2. **Inference & state:** `Runners._process` verifies clip hashes, steps the detector at `frameStride`, feeds the tracker, updates `QueueEngine`, records CPU latency (`p50`/`p95`), and saves normalized frame boxes + transitions into an ephemeral memory dict (`_overlays`) capped at 3600 frames and `<= 30` minutes.
3. **Persistence & recovery:** Each processed frame checkpoints aggregate counts (`queue_aggregate_windows`), transition events (`queue_transitions`, deduped by `SHA-256(run:track:version)`), and worker health (`processing_health`) atomically inside SQLite. On `INTERRUPTED` restart recovery, `Runners.resume` replays deterministically from frame 0.
4. **Readouts:** Summaries enrich SQLite read models with live CPU latency and steady-state `estimate_wait(L, lambda)`; CSV exports include aggregate second rows only (zero track IDs or pixels) with formula prefix escaping.

## API reference

All errors share `{"error": {"code", "message", "correlationId"}}` (`422` validation, `409` conflict, `412` stale ETag, `428` missing `If-Match`, `429` rate/concurrency limit with `Retry-After`).

| Endpoint | Purpose & example request / response |
| --- | --- |
| `GET /api/v1/meta` | Runtime mode and upload caps. Response: `{"mode":"local","webcamEnabled":false,"maxUploadBytes":200000000,"maxClipSeconds":1800,"uploadTtlSeconds":1800,"banner":false}` |
| `GET /api/v1/catalog` · `POST /api/v1/uploads` | Lists sample/uploaded clips (`frame.jpg` & `video`); `POST /uploads` streams raw video (`Content-Type: video/mp4` or `video/webm`) and returns `201` with `clipSchema`. |
| `POST /api/v1/queues` · `PATCH /api/v1/queues/{id}` | Creates/updates queue config (`If-Match: "1"` required on PATCH). Request body: `{"sourceId":"orderly","name":"Lane 1","timezone":"UTC","detector":"yolox","tracker":"bytetrack","confidence":0.3,"nmsIou":0.45,"frameStride":2,"waitWindowSeconds":60,"roiPolygon":[{"x":0.2,"y":0.3},{"x":0.8,"y":0.3},{"x":0.8,"y":0.8},{"x":0.2,"y":0.8}],"exitLine":{"a":{"x":0.7,"y":0.2},"b":{"x":0.7,"y":0.8},"serviceSide":"right"}}` |
| `POST /api/v1/queue-runs` · `stop` · `resume` · `DELETE` | Starts (`{"queueId":"...","clipId":"orderly","speed":4}` -> `202`), stops, resumes (`202`), or cascades delete (`204`, also removes demo upload if referenced). |
| `GET /api/v1/queue-runs/{run}/summary` · `stream` · `overlay` · `timeline` · `events` · `export.csv` | `summary` & `stream` (SSE) return queue length, depart counts, dwell `p50`/`p90`, `estimatedWaitSeconds`, `waitReason`, `arrivalRatePerMinute`, `latencyMsP50`/`P95`; `overlay` returns `{clipId, width, height, durationSeconds, roiPolygon, exitLine, frames, events}` or `204` after TTL expiry. |
| `GET /api/v1/evaluation/results` · `blind-export` · `failures/{name}` · `annotations` · `ground-truth` | Returns `realEvaluation` (real test matrix, `provenanceBreakdown`, and 4 cleared failure items) alongside synthetic `scenes`; `blind-export` downloads blank annotation JSON templates without predictions (`split` or `run_id`); `PUT /ground-truth/{second}` saves observed queue length truth (`0..500`, optional `annotator`). |
| `GET /health/live` · `GET /health/ready` | Liveness (`{"status":"ok"}`) and SQLite query check (`{"status":"ready"}`). |

## Data model

- **SQLite tables (`001_init.sql`, `002_ground_truth_and_uploads.sql`):** `queue_configs(id, version, payload)`, `queue_runs(id, queue_id, config_version, config, clip_hash, status, speed, created, ended, error)`, `queue_transitions(event_id, run_id, version, seconds, outcome, confidence, dwell)`, `queue_aggregate_windows(run_id, second, length, confidence)`, `processing_health(run_id, frame, seconds, updated, last_usable, length, confidence, unusable)`, `evaluation_annotations(id, run_id, version, seconds, outcome, reason, actor, created)`, and `evaluation_ground_truth(run_id, second, length, annotator, created)`.
- **Memory-only ephemeral state:** `UploadStore` (`data_dir/uploads` or `tmpfs` in containers, `<= 1800` s TTL), `_overlays` (`<= 16` runs, `<= 3600` frames, `<= 1800` s TTL), `_pictures` (`<= 16`), and `_latencies` (`<= 16` deques of `<= 2000` samples).

## Architecture decisions

| Decision | Rationale, alternatives, and tradeoffs |
| --- | --- |
| ADR-01 Real split + synthetic regression separation | Held-out test clips from Wikimedia Commons and MOT17 measure real accuracy; authored synthetic scenes stay cleanly isolated as deterministic regression fixtures. |
| ADR-02 Default YOLOX-s CPU ONNX detector (`onnxruntime`) | Replaces MOG2 by default after reducing pooled real test-split MAE from `12.75` (`motion + bytetrack`) to `6.77` (`yolox + bytetrack`) and boosting scored-clip till recall `0.18 -> 0.71` (`156.3 ms` pooled p50 CPU). `ReferenceDetector` refuses occupied first frames (`non_empty_calibration`). No AGPL Ultralytics dependencies. |
| ADR-03 Single-process modular monolith + SQLite WAL | Explicit `domain/`, `vision/`, `store/`, `service/`, `api/` layers run in one process without Kafka/Postgres operational complexity. |
| ADR-04 Foot-point hysteresis + finite till line | Using bottom-center coordinates rather than box centers tracks floor position; two-frame hysteresis (`band=0.012`) filters edge jitter without claiming payment when crossing the counter. |
| ADR-05 Replay from frame 0 on crash recovery | Preserves identical detector background/Kalman state across restarts; deterministic event IDs keep retries idempotent at the cost of linear clip replay. |
| ADR-06 Bounded in-memory overlay playback | Streams `/api/v1/queue-runs/{id}/overlay` cleanly during the session without saving pixels, faces, or track IDs in SQLite or CSVs. |
| ADR-07 Gated Little's law (`W = L / lambda`) | Complements observed dwell when exits are sparse; hides itself when stale, warm-up is incomplete, or `lambda < 0.5/min` and warns that surges violate steady state. |
| ADR-08 Separate `local` and public `demo` security bounds | `local` permits only addresses reachable on your own computer; `demo` enables `0.0.0.0`, proxy `Host` matching, pre-decode `429 Retry-After` rate/concurrency caps, `<=30` min TTL, CPU/duration caps, and permanent demo notice banner. |
| ADR-09 Kalman SORT & ByteTrack with `retail-footfall` note | `ByteTracker` outperformed `SortTracker` and greedy IoU on pooled MOT17 IDF1 (`0.502` vs `0.447` vs `0.419`) and lowered pooled real queue MAE (`6.77` vs `7.84` vs `8.08`). **Note:** `tracker.py`, `sort_tracker.py`, `byte_tracker.py`, `decode.py`, `types.py`, `yolox.py`, `detector.py`, and `domain/geometry.py` intentionally duplicate `retail-footfall` as candidates for a future shared tracking package; edits stay isolated to this repository. |

## Security, testing, and deployment

- **Guards:** Strict CSP (`media-src 'self' blob:`, `frame-ancestors 'none'`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, JSON body size cap (`64 KB`), container magic-byte verification (`MP4`/`WebM`), `Host` allowlist + same-origin check, formula-safe CSV quoting, sanitized error envelopes, zero faces in persisted data or docs screenshots.
- **Testing & checks:** Full verification gate (`npm run check -- --e2e`) documented in [testing.md](testing.md); historical synthetic baseline checks archived in [history.md](history.md).
- **Deployment:** Multi-stage non-root [Dockerfile](../Dockerfile) (`1.08 GB`, verified locally in WSL Docker `29.1.3`: `3.9 s` readiness startup, `85.4 MiB` idle, `245.6 MiB` under ONNX YOLOX) + `tmpfs` [compose.yaml](../compose.yaml) documented in [deploy.md](deploy.md) (Linux VPS + Caddy recommended; HF Spaces Docker alternative). Public VPS TLS deployment and live `compose` + Caddy routing remain unverified until provisioned.

## Traceability appendix

| Feature | Done when | Code | Status | How it was checked | Risk |
| --- | --- | --- | --- | --- | --- |
| Real evaluation split & truth UI | Disjoint train/test split, provenance breakdown, blind export/review, second-by-second & event annotations | [`real_benchmark.py`](../backend/src/queue_analytics/evaluation/real_benchmark.py), [`blind_export.py`](../backend/src/queue_analytics/evaluation/blind_export.py), [`evaluation.py`](../backend/src/queue_analytics/api/evaluation.py), [`RealEvaluation.tsx`](../src/features/RealEvaluation.tsx) | Verified | `pytest test_fetch_scripts.py`, `test_real_evaluation.py`, `real_benchmark --split test`, Vitest, Playwright E2E | Independent human queue review `pending`; staged recordings pending user capture |
| Default YOLOX CPU + Ref empty check | `onnxruntime` YOLOX default, configurable conf/NMS/stride, latency p50/p95 | [`yolox.py`](../backend/src/queue_analytics/vision/yolox.py), [`reference.py`](../backend/src/queue_analytics/vision/reference.py), [`pipeline.py`](../backend/src/queue_analytics/vision/pipeline.py) | Verified | `test_yolox.py`, `test_fixed_reference.py`, `real-results.md` | Dense rear occlusion (`14.92` MAE on `minsk_queue_1`) |
| Kalman SORT + ByteTrack tracker | SORT + two-stage ByteTrack + MOT17 IDF1 comparison | [`sort_tracker.py`](../backend/src/queue_analytics/vision/sort_tracker.py), [`byte_tracker.py`](../backend/src/queue_analytics/vision/byte_tracker.py), [`mot_eval.py`](../backend/src/queue_analytics/evaluation/mot_eval.py) | Verified | `test_tracker.py`, `test_mot_eval.py`, MOT17 benchmarks | Shared code duplication with `retail-footfall` |
| Streamed upload & Canvas overlay | Bounded `.mp4`/`.webm` upload, resized polygon editor, hatched canvas overlay + table | [`uploads.py`](../backend/src/queue_analytics/vision/uploads.py), [`ShapeCanvas.tsx`](../src/features/ShapeCanvas.tsx), [`OverlayPlayer.tsx`](../src/features/OverlayPlayer.tsx) | Verified | `test_uploads_and_overlay.py`, `overlayAndUpload.test.tsx`, Playwright E2E | Large uploads on slow CPU still constrained by host RAM |
| Little's law wait estimate | `W = L / lambda` gated on freshness & arrival rate + entry/retro MAE/bias check | [`summary.py`](../backend/src/queue_analytics/domain/summary.py), [`RunMetrics.tsx`](../src/features/RunMetrics.tsx) | Verified | `test_estimated_wait.py`, `real-results.md` | Non-steady arrival surges over-estimate dwell (`+37.4` s entry / `+59.5` s retro bias on `MOT17-04-FRCNN`) |
| Public demo mode & container | Rate/concurrency `429 Retry-After`, `<=30` min TTL, CPU cap, banner, Dockerfile | [`demo_limits.py`](../backend/src/queue_analytics/service/demo_limits.py), [`Dockerfile`](../Dockerfile), [`deploy.md`](deploy.md) | Verified (app & Docker image) / Not run (public VPS Caddy) | `test_demo_mode.py`, `workspace.test.tsx`, WSL Docker `29.1.3` build & `/health/ready` smoke check (`85.4 MiB` idle / `245.6 MiB` YOLOX) | Real multi-tenant load and Hugging Face free-tier memory untested |
