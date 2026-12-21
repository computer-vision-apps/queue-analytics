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
| [`api/session.py`](../backend/src/queue_analytics/api/session.py), [`service/visitors.py`](../backend/src/queue_analytics/service/visitors.py), [`store/visitors.py`](../backend/src/queue_analytics/store/visitors.py), [`operations.py`](../backend/src/queue_analytics/store/operations.py) | Demo visitor sessions and the owner each data route works for, expiry and cleanup, and `Idempotency-Key` replay records |
| [`store/db.py`](../backend/src/queue_analytics/store/db.py), [`repo.py`](../backend/src/queue_analytics/store/repo.py), [`read.py`](../backend/src/queue_analytics/store/read.py), [`backup.py`](../backend/src/queue_analytics/store/backup.py) | SQLite WAL schema migrations, atomic checkpointing, event ID deduplication, append-only annotations, ground-truth second counts, TTL expiry, and backup/restore CLI |
| [`api/`](../backend/src/queue_analytics/api/) & [`evaluation/`](../backend/src/queue_analytics/evaluation/) | FastAPI JSON/SSE/media routes, host/origin/body guard middleware, real test benchmark (`real_benchmark.py`), MOT17 `motmetrics` scoring (`mot_eval.py`), blind template exporter (`blind_export.py`), and cleared failure gallery generator (`failure_gallery.py`) |
| [`src/`](../src/) & [`public/queue-analytics.model.json`](../public/queue-analytics.model.json) | React UI, Zod API validation, aspect-matched `ShapeCanvas`, `<canvas>` + `<video>` `OverlayPlayer`, `RealEvaluationSection`, demo banner, and localization model |

## Data flow

1. **Ingress & setup:** In demo mode the browser first opens a session, and uploads are refused unless enabled. Uploaded `.mp4`/`.webm` clips stream through pre-decode rate/concurrency checks into `UploadStore` under their owner (`<= 1800` s TTL), while `first_usable_frame` extracts a preview JPEG without holding raw video permanently.
2. **Inference & state:** `Runners._process` verifies clip hashes, steps the detector at `frameStride`, feeds the tracker, updates `QueueEngine`, records CPU latency (`p50`/`p95`), and saves normalized frame boxes + transitions into an ephemeral memory dict (`_overlays`) capped at 3600 frames and `<= 30` minutes.
3. **Persistence & recovery:** Each processed frame checkpoints aggregate counts (`queue_aggregate_windows`), transition events (`queue_transitions`, deduped by `SHA-256(run:track:version)`), and worker health (`processing_health`) atomically inside SQLite. On `INTERRUPTED` restart recovery, `Runners.resume` replays deterministically from frame 0.
4. **Readouts:** Summaries enrich SQLite read models with CPU latency and a causal `forecast_wait` from current queue length and recent observed transitions. CSV exports keep recorded aggregate seconds, omit tracks and pixels, use formula prefix escaping, and are served with `Cache-Control: no-store`. History flags exports from incomplete or stale runs.

## API reference

All errors share `{"error": {"code", "message", "correlationId"}}` (`400` bad `Idempotency-Key`, `401` `session_required`/`session_expired`, `403` `uploads_disabled`, `422` validation, `409` conflict, `412` stale ETag, `428` missing `If-Match`, `429` rate, concurrency or capacity limit).

In demo mode every route except health, `meta`, `session`, evaluation results and failure pictures needs the `qa_visitor` cookie. Lists hold only the caller's records plus the shared samples, and another visitor's ID gets the same `404` as an unknown one. `POST /queues` and `POST /queue-runs` accept an `Idempotency-Key` header (8–80 of `A-Za-z0-9._:-`): repeating a key returns the first result with `Idempotency-Replayed: true`, and reusing it for a different body is a `409`.

| Endpoint | Purpose & example request / response |
| --- | --- |
| `GET /api/v1/meta` | Runtime mode, upload permission and caps. Response: `{"mode":"local","webcamEnabled":false,"maxUploadBytes":200000000,"maxClipSeconds":1800,"uploadTtlSeconds":1800,"uploadsEnabled":true,"runRetentionSeconds":2592000,"banner":false}` |
| `POST /api/v1/session` | Demo: opens or resumes a visitor session, sets the `HttpOnly`, `SameSite=Strict` cookie (`Secure` unless the host is loopback) and returns `{"visitorId","expiresAt"}`. Local mode returns nulls and sets nothing. |
| `GET /api/v1/catalog` · `POST /api/v1/uploads` | Lists sample/uploaded clips. The video route accepts optional `playback=1` to return the catalog's verified WebM copy when configured. Otherwise it returns the analysis video. `POST /uploads` streams raw MP4 or WebM and returns `201` with `clipSchema`. |
| `POST /api/v1/queues` · `PATCH /api/v1/queues/{id}` | Creates/updates queue config (`If-Match: "1"` required on PATCH). Request body: `{"sourceId":"orderly","name":"Lane 1","timezone":"UTC","detector":"yolox","tracker":"bytetrack","confidence":0.3,"nmsIou":0.45,"frameStride":2,"waitWindowSeconds":60,"roiPolygon":[{"x":0.2,"y":0.3},{"x":0.8,"y":0.3},{"x":0.8,"y":0.8},{"x":0.2,"y":0.8}],"exitLine":{"a":{"x":0.7,"y":0.2},"b":{"x":0.7,"y":0.8},"serviceSide":"right"}}` |
| `POST /api/v1/queue-runs` · `stop` · `resume` · `DELETE` | Starts (`{"queueId":"...","clipId":"orderly","speed":4}` -> `202`), stops, resumes (`202`), or cascades delete (`204`, also removes demo upload if referenced). |
| `GET /api/v1/queue-runs/{run}/summary` · `stream` · `overlay` · `timeline` · `events` · `export.csv` | `summary` & `stream` (SSE) return queue length, depart counts, dwell `p50`/`p90`, `estimatedWaitSeconds`, `waitReason`, `arrivalRatePerMinute`, `latencyMsP50`/`P95`; `overlay` returns `{clipId, width, height, durationSeconds, roiPolygon, exitLine, frames, events}` or `204` after TTL expiry. |
| `GET /api/v1/evaluation/results` · `blind-export` · `failures/{name}` · `annotations` · `ground-truth` | Returns `realEvaluation` (real test matrix, `provenanceBreakdown`, and 4 cleared failure items) alongside synthetic `scenes`; `blind-export` downloads blank annotation JSON templates without predictions (`split` or `run_id`); `PUT /ground-truth/{second}` saves observed queue length truth (`0..500`, optional `annotator`). |
| `GET /health/live` · `GET /health/ready` | Liveness (`{"status":"ok"}`) and SQLite query check (`{"status":"ready"}`). |

## Data model

- **SQLite tables (`001_init.sql`, `002_ground_truth_and_uploads.sql`, `003_visitor_ownership.sql`):** `queue_configs(id, version, payload, owner)`, `visitor_sessions(token_hash, owner, created, expires)`, `operations(owner, kind, key, fingerprint, result, created)`, `queue_runs(id, queue_id, config_version, config, clip_hash, status, speed, created, ended, error)`, `queue_transitions(event_id, run_id, version, seconds, outcome, confidence, dwell)`, `queue_aggregate_windows(run_id, second, length, confidence)`, `processing_health(run_id, frame, seconds, updated, last_usable, length, confidence, unusable)`, `evaluation_annotations(id, run_id, version, seconds, outcome, reason, actor, created)`, and `evaluation_ground_truth(run_id, second, length, annotator, created)`. Runs, events and annotations are owned through their queue configuration. An empty owner is the local operator, which includes every row written before migration 003: a demo never shows or purges those.
- **Memory-only ephemeral state:** `UploadStore` (`data_dir/uploads` or `tmpfs` in containers, `<= 1800` s TTL), `_overlays` (`<= 16` runs, `<= 3600` frames, `<= 1800` s TTL), `_pictures` (`<= 16`), and `_latencies` (`<= 16` deques of `<= 2000` samples).

## Architecture decisions

| Decision | Rationale, alternatives, and tradeoffs |
| --- | --- |
| ADR-01 Real split + synthetic regression separation | Held-out test clips from Wikimedia Commons and MOT17 measure real accuracy; authored synthetic scenes stay cleanly isolated as deterministic regression fixtures. |
| ADR-02 Source-based detector defaults | YOLOX-s remains the upload default after reducing baseline real test-split queue MAE from `12.75` to `6.77` with ByteTrack and improving till recall from 0.18 to 0.71. Orderly checkout uses adaptive motion and the existing synthetic geometry. Saved and manually selected detectors take precedence. |
| ADR-03 Single-process modular monolith + SQLite WAL | Explicit `domain/`, `vision/`, `store/`, `service/`, `api/` layers run in one process without Kafka/Postgres operational complexity. |
| ADR-04 Foot-point hysteresis + finite till line | Using bottom-center coordinates rather than box centers tracks floor position; two-frame hysteresis (`band=0.012`) filters edge jitter without claiming payment when crossing the counter. |
| ADR-05 Replay from frame 0 on crash recovery | Preserves identical detector background/Kalman state across restarts; deterministic event IDs keep retries idempotent at the cost of linear clip replay. |
| ADR-06 Bounded in-memory overlay playback | Streams `/api/v1/queue-runs/{id}/overlay` cleanly during the session without saving pixels, faces, or track IDs in SQLite or CSVs. |
| ADR-07 Gated Little's law (`W = L / lambda`) | Requires a usable headcount, at least two joins and two till arrivals in the trailing window, at most one event of imbalance, and at least 0.5 observed joins/min. Two events establish repeated flow; a tolerance of one allows for a person still moving through the queue. The guard withholds forecasts under weak evidence and does not establish steady state or predictive accuracy. |
| ADR-08 Separate `local` and public `demo` security bounds | `local` permits only addresses reachable on your own computer; `demo` enables `0.0.0.0`, proxy `Host` matching, pre-decode `429 Retry-After` rate/concurrency caps, `<=30` min TTL, CPU/duration caps, and permanent demo notice banner. |
| ADR-09 Kalman SORT & ByteTrack with `retail-footfall` note | `ByteTracker` outperformed `SortTracker` and greedy IoU on pooled MOT17 IDF1 (`0.502` vs `0.447` vs `0.419`) and lowered pooled real queue MAE (`6.77` vs `7.84` vs `8.08`). **Note:** `tracker.py`, `sort_tracker.py`, `byte_tracker.py`, `decode.py`, `types.py`, `yolox.py`, `detector.py`, and `domain/geometry.py` intentionally duplicate `retail-footfall` as candidates for a future shared tracking package; edits stay isolated to this repository. |
| ADR-10 Server-issued visitor ownership | The demo resolves a random cookie token by its SHA-256. Expiry is `QUEUE_ANALYTICS_DEMO_TTL_SECONDS` of inactivity and 24 h at most. SQLite verifies and renews a live session in one write transaction, so overlapping requests cannot shorten the idle window or revive a departed session. The demo sweeps for expired data every 30 s and during request handling. Each visitor is capped at 3 uploads, 20 queues and 4 cached overlays, and a full upload store refuses the newcomer. Local mode keeps one operator and needs no cookie. [SQLite transaction semantics](https://www.sqlite.org/lang_transaction.html) · [OWASP session expiration](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html#session-expiration) |
| ADR-11 Repeat-safe creation | The browser keeps a key per unconfirmed intent for 30 minutes and serialises it, so a lost reply followed by reload and retry returns the first queue or run. A deliberate new start gets a new key. Server records are pruned after a day. |
| ADR-12 Stable sample evidence | `samples/manifest.json` is rewritten only when analysis evidence changes. VP8 copies are not byte-reproducible, so their hashes go to the generated, untracked `samples/playback.json`, and a copy whose recorded hash still matches is not encoded again. A manifest's own `playback` entry is still honoured. |

## Security, testing, and deployment

- **Guards:** Strict CSP (`media-src 'self' blob:`, `frame-ancestors 'none'`), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, JSON body size cap (`64 KB`), container magic-byte verification (`MP4`/`WebM`), `Host` allowlist + same-origin check, formula-safe CSV quoting, sanitized error envelopes, zero faces in persisted data or docs screenshots.
- **Testing & checks:** Full verification gate (`npm run check -- --e2e`) documented in [testing.md](testing.md); historical synthetic baseline checks archived in [history.md](history.md).
- **Deployment:** Multi-stage non-root [Dockerfile](../Dockerfile) (`1.08 GB`, verified locally in WSL Docker `29.1.3`: `3.9 s` readiness startup, `85.4 MiB` idle, `245.6 MiB` under ONNX YOLOX) + `tmpfs` [compose.yaml](../compose.yaml) documented in [deploy.md](deploy.md) (Linux VPS + Caddy recommended; HF Spaces Docker alternative). Public VPS TLS deployment and live `compose` + Caddy routing remain unverified until provisioned.

## Forecast verification

On December 13, 2026, the Windows checkout at `50f50f8` plus local changes ran the unchanged split at stride 2 in Python 3.13.15. The truth hash was `ae843e02a1ee`. The development baseline for YOLOX-s + ByteTrack had a 10.211 s MAE and +10.211 s bias over 6 of 6 eligible entries, all in MOT17-09-FRCNN. At the labeled entry times the old calculation could produce a number from joins alone, including before till throughput was established or when arrivals and till crossings diverged. The guarded development run withheld all six: two for low arrivals, one for low till throughput, and three for unbalanced flow. Tests append future headcounts, joins and till arrivals and assert the earlier result is identical.

The guard was set before the held-out run. Three held-out clips had no labeled dwell. The nine eligible entries came from the two MOT17 sequences, whose queue events are derived from human bounding boxes. The table lists error on issued predictions and separate exclusion counts. Positive bias means overestimation.

| Detector + tracker | Entry MAE (s) | Entry bias (s) | Issued / eligible | Excluded |
| --- | ---: | ---: | ---: | --- |
| Motion + Greedy | 14.478 | −14.478 | 3 / 9 | 4 low arrivals, 2 unbalanced |
| Motion + SORT | 8.166 | +8.166 | 2 / 9 | 7 low arrivals |
| Motion + ByteTrack | 8.166 | +8.166 | 2 / 9 | 7 low arrivals |
| Reference + Greedy, SORT, or ByteTrack | — | — | 0 / 9 each | 9 missing or stale headcounts each |
| YOLOX-s + Greedy | 13.222 | +13.222 | 3 / 9 | 1 low arrivals, 5 unbalanced |
| YOLOX-s + SORT | 13.056 | +13.056 | 3 / 9 | 3 low arrivals, 3 unbalanced |
| YOLOX-s + ByteTrack | 24.584 | +24.584 | 4 / 9 | 2 low arrivals, 3 unbalanced |

YOLOX-s + ByteTrack issued two forecasts on MOT17-02-FRCNN and two on MOT17-04-FRCNN. Its historical entry result was 38.0 s MAE and +38.0 s bias on 9/9. Its separately calculated retrospective error was 43.478 s MAE and +43.478 s bias on 9/9 in the rerun. The coverage change prevents an equal-sample accuracy comparison. The held-out error remains large, and independent queue-event review is pending. [Historical benchmark](../evaluation/results/real-results.md)

Reproduce the updated entry results with `node tools/run-python.mjs -m queue_analytics.evaluation.real_benchmark --split test --stride 2 --out .tmp/v4-forecast-test`. The generated JSON includes excluded cases grouped by reason for each detector, tracker and clip. Use the existing approved assets from the [dataset register](dataset-register.md).

## Sample playback verification

**Try demo** uses the existing Orderly checkout analysis frames with adaptive motion and ByteTrack. It recorded two joins, two till arrivals, zero losses, two complete tracks and 4.2 s median observed dwell. The generated MPEG-4 Part 2 sample stream could be decoded by OpenCV but failed browser playback in Edge. The sample generator now writes a VP8 WebM copy from the same scene and frame clock. The optional playback manifest entry has a separate hash and a confined path. Browser playback requests the copy while analysis, resume, and original media requests use the original MP4 identity. A browser decode failure leaves the recorded counts, event timeline and CSV available.

On December 13, 2026, `npm run samples` left all 34 files that existed beforehand byte-identical, added `samples/playback.json`, and all 11 playback copies passed their hash check and answered a range request with `206 video/webm`.

On December 13, 2026, `npm run samples` generated 11 playback copies. Each passed hash, dimension, frame-rate and frame-count checks against the catalog. The 11 analysis MP4 files retained their exact SHA-256 hashes. A loopback smoke check confirmed the original MP4 route, a 206 WebM range response, actual keyboard playback and seeking, and the aggregate CSV download. Edge checks covered 320 px, desktop, 200% text and 200% CSS zoom. A separate edit check preserved saved decimal detector settings and geometry with Advanced settings closed, and focused the invalid field when validation reopened the section.

`npm run check -- --e2e` passed on Windows from `50f50f8` plus local changes with Node 22.13.1 and Python 3.13.15. The run passed 86 frontend tests, 185 Python tests and 12 Edge scenarios, including crash and resume, and caught all five guard mutations. Python branch coverage was 91.05%. The Windows event loop logged connection resets during browser disconnects. The completed workflows and their outputs remained available.

## Visitor verification

On December 14, 2026, the Windows loopback check used revision `50f50f8` plus the working-tree changes, Node 22.13.1, Python 3.13.15 and SQLite 3.50.4. `npm run samples` preserved the tracked manifest exactly. All 11 analysis clips and playback copies matched their respective hashes, and all playback copies matched their dimensions, frame rates and frame counts and decoded a frame.

`test_visitor_isolation.py` reproduced a premature expiry by overlapping two renewals on separate SQLite connections. The older request used to overwrite the later expiry. With atomic renewal, the same test passed through the newer idle deadline and refused the session once it expired. `demo-visitors.spec.ts` opens two tabs together and verifies they receive the same server-issued visitor ID and can see the same work after reload. It uses separate profiles to check private media, saved links, expiry, upload settings failure, and reconciling a lost `202` response. The reconciled Orderly checkout run has two joins, two till arrivals, zero losses and a 4.2 s median dwell, and a subsequent intentional start creates a second run. Local API tests also cover denied writes, controls, exports, rate and capacity boundaries, restart, and unowned legacy records. Hosted and multi-instance behavior remain unverified.

`npm run check -- --e2e` passed all gates with 109 frontend tests, 216 Python tests, five guard mutation controls and 17 Edge scenarios, including keyboard workflows and 320 px and desktop layouts. The visitor session API, service and store each reached 100% Python line and branch coverage. The Windows loopback server logged connection resets during browser checks. All assertions passed.

## Traceability appendix

| Feature | Done when | Code | Status | How it was checked | Risk |
| --- | --- | --- | --- | --- | --- |
| Real evaluation split & truth UI | Disjoint train/test split, provenance breakdown, blind export/review, second-by-second & event annotations | [`real_benchmark.py`](../backend/src/queue_analytics/evaluation/real_benchmark.py), [`blind_export.py`](../backend/src/queue_analytics/evaluation/blind_export.py), [`evaluation.py`](../backend/src/queue_analytics/api/evaluation.py), [`RealEvaluation.tsx`](../src/features/RealEvaluation.tsx) | Verified | `pytest test_fetch_scripts.py`, `test_real_evaluation.py`, `real_benchmark --split test`, Vitest, Playwright E2E | Independent human queue review `pending`; staged recordings pending user capture |
| Default YOLOX CPU + Ref empty check | `onnxruntime` YOLOX default, configurable conf/NMS/stride, latency p50/p95 | [`yolox.py`](../backend/src/queue_analytics/vision/yolox.py), [`reference.py`](../backend/src/queue_analytics/vision/reference.py), [`pipeline.py`](../backend/src/queue_analytics/vision/pipeline.py) | Verified | `test_yolox.py`, `test_fixed_reference.py`, `real-results.md` | Dense rear occlusion (`14.92` MAE on `minsk_queue_1`) |
| Kalman SORT + ByteTrack tracker | SORT + two-stage ByteTrack + MOT17 IDF1 comparison | [`sort_tracker.py`](../backend/src/queue_analytics/vision/sort_tracker.py), [`byte_tracker.py`](../backend/src/queue_analytics/vision/byte_tracker.py), [`mot_eval.py`](../backend/src/queue_analytics/evaluation/mot_eval.py) | Verified | `test_tracker.py`, `test_mot_eval.py`, MOT17 benchmarks | Shared code duplication with `retail-footfall` |
| Streamed upload & Canvas overlay | Bounded `.mp4`/`.webm` upload, resized polygon editor, hatched canvas overlay + table | [`uploads.py`](../backend/src/queue_analytics/vision/uploads.py), [`ShapeCanvas.tsx`](../src/features/ShapeCanvas.tsx), [`OverlayPlayer.tsx`](../src/features/OverlayPlayer.tsx) | Verified | `test_uploads_and_overlay.py`, `overlayAndUpload.test.tsx`, Playwright E2E | Large uploads on slow CPU still constrained by host RAM |
| Little's law wait estimate | Withholds sparse, unbalanced or stale flow. Later observations cannot affect entry forecasts. | [`summary.py`](../backend/src/queue_analytics/domain/summary.py), [`real_benchmark.py`](../backend/src/queue_analytics/evaluation/real_benchmark.py), [`RunMetrics.tsx`](../src/features/RunMetrics.tsx) | Guard tested | `test_estimated_wait.py`, `test_real_evaluation.py`; December 4 measurements are preserved as baseline | Independent queue-event labels pending |
| Public demo mode & container | Rate/concurrency `429 Retry-After`, `<=30` min TTL, CPU cap, banner, Dockerfile | [`demo_limits.py`](../backend/src/queue_analytics/service/demo_limits.py), [`Dockerfile`](../Dockerfile), [`deploy.md`](deploy.md) | Verified (app & Docker image) / Not run (public VPS Caddy) | `test_demo_mode.py`, `workspace.test.tsx`, WSL Docker `29.1.3` build & `/health/ready` smoke check (`85.4 MiB` idle / `245.6 MiB` YOLOX) | Real multi-tenant load and Hugging Face free-tier memory untested |
| Visitor isolation | No visitor can read, change or remove another's records or media; lost sessions are explained; uploads default off | [`session.py`](../backend/src/queue_analytics/api/session.py), [`repo.py`](../backend/src/queue_analytics/store/repo.py), [`useVisit.ts`](../src/lib/useVisit.ts) | Verified on loopback | `test_visitor_isolation.py`, `test_idempotency.py`, `visitor.test.tsx`, `demo-visitors.spec.ts` | The Docker image was not rebuilt and no hosted deployment was tested |
