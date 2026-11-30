# Smart Checkout Queue Analytics

CV-02, the third app in the current computer vision workspace (original program order 05). Local analysis of synthetic checkout clips using CPU-only Python, OpenCV, FastAPI, SQLite and React. Implementation status is tracked below.

## Next engineering milestone

M0–M5 are implemented in the synthetic profile. The November 27 follow-up added **Frozen motion with exposure correction** as an optional detector. On the new development scene it recovered four one-second observations and the till arrival. The historical sealed exposure run measured 1.125 people MAE with 8/17 usable observations. The candidate's next accuracy check is a newly frozen scene set after owner review. [Development results](../evaluation/results/exposure-development/results.md) · [Sealed evidence](../evaluation/results/sealed/results.md).

The detector estimates and validates a scene-wide brightness multiplier before frozen background subtraction. The domain still uses the directed till crossing to establish arrival. Dwell requires a witnessed join and an accepted till crossing on the same track. [Exposure correction](../backend/src/queue_analytics/vision/exposure.py) · [Queue transitions](../backend/src/queue_analytics/domain/engine.py).

Reproduce the paired comparison and full gate from the repository root after the README setup.

```powershell
npm.cmd run samples
node tools/run-python.mjs -m queue_analytics.evaluation.experiments --only development_exposure --detectors frozen exposure_frozen --out evaluation/results/exposure-development
npm.cmd run check -- --e2e
```

The combined command includes the built Edge workflow on port 8021. Local manual testing uses the built UI on 8020. For A11Y-03 record the screen reader, browser and what is announced during geometry editing, start, loss of data and recovery. Record the actual human observation.

The [requirements](../../../portfolio_cv_backend_plan/projects/CV-02_QUEUE.md) define the product. The [app assignment](../../Handoffs/CV-02_QUEUE_PROMPT.md) gives current ownership and the external instruction paths. Record new measurements in the dated checks section, including the split, environment, command and unresolved owner checks.

## Contents

[Scope](#1-scope-and-boundaries) · [Overview](#2-system-overview) · [Decisions](#3-decisions-adrs) · [Ownership](#4-source-ownership) · [Platforms](#5-platform-adapters) · [Screens](#6-screens-and-navigation) · [Flows](#7-flows) · [Data](#8-domain-and-persistence) · [API](#9-api-contracts) · [Native](#10-native-integration) · [Privacy](#11-privacy-security-and-egress) · [Design](#12-design-and-accessibility) · [Evaluation](#13-evaluation) · [Build](#14-build-test-and-release) · [Traceability](#15-requirements-traceability) · [Checks](#16-dated-checks) · [Limits](#17-limits) · [Extension](#18-extension-rules)

## 1. Scope and boundaries

An analyst defines the queue and till on a synthetic checkout clip, watches estimates, then reviews mistakes. A developer can reproduce the results and explain failure cases. The default catalog accepts generated, hash-verified clips only. Real footage and cameras require separate approval, data rights and a review. No payment, employee scoring, identity, audio, hosting or multiuser services. Acceptance requires credible ground truth, stale state during outage, recovery without duplicate events and accessible responsive controls.

## 2. System overview

```mermaid
flowchart LR
    C[Registered synthetic clip] --> D[Bounded decode]
    D --> P[Preprocess frame]
    P --> I[Detect people]
    I --> T[Track with temporary IDs]
    T --> G[Queue geometry and outcomes]
    G --> S[(SQLite events and aggregates)]
    S --> A[FastAPI REST and SSE]
    A --> U[React workspace]
    T --> V[Ephemeral preview]
    V --> A
    X[Scripted truth] --> E[Evaluation]
    G --> E
```

## 3. Decisions (ADRs)

| Decision | Alternatives and tradeoff |
| --- | --- |
| ADR-01 Synthetic clips with scripted truth | Rights and labels can be reproduced on CPU. One renderer creates a domain gap. Exit through explicit approval for separately registered media. |
| ADR-02 Measure adaptive MOG2 first | Compare frozen learning after known empty warmup, a reference background and fixed YOLOX. Frozen background can survive a stationary actor and fail on camera or lighting changes. Select a default only from tuning evidence. |
| ADR-03 Use normalized bottom-center geometry and directed finite till crossings | Centroids are less representative of floor position. Require a band and stable observations to suppress jitter. Missed and ambiguous outcomes stay visible. |
| ADR-04 Local modular backend and SQLite, one application process | Keep decode, tracking, queue domain and store separate. No broker or distributed database for a local analyst. |
| ADR-05 Resume recorded clips by deterministic replay | Short rewind loses detector and tracker state. Replay costs increase with bounded clip length. Tests must prove idempotent writes and the same final result. |
| ADR-06 SSE updates with a client TTL | A one-way stream suffices. When updates stop for six seconds, the browser downgrades the last live observation. |
| ADR-07 Content keys and static local assets | One validated public JSON with bundled fallback. Serve local assets only. |
| ADR-08 Offer exposure correction as a separate frozen detector | A bounded median gain with a scene-agreement gate keeps the same tracker and queue rules. The development benefit costs CPU time and assumes a static view and empty warmup. The default is frozen motion. |
| ADR-09 Track with Kalman SORT and ByteTrack, note shared duplication | `SortTracker` (Kalman + Hungarian) and `ByteTracker` (two-stage high/low association) replace greedy IoU by default (`bytetrack` won MOT17 IDF1 across sequences). Note: this tracker implementation duplicates the `retail-footfall` repository and is a candidate for a future shared tracking package. |

## 4. Source ownership

| Owner | Responsibility |
| --- | --- |
| Backend domain | Pure normalized geometry, ordered observations, explicit queue transitions |
| Backend vision | Decode, detect, track, preview |
| Backend store | Migrations, atomic frame checkpoint, event uniqueness, annotations, retention and backup |
| Backend service/API | Run lifecycle, bounded workers/subscriptions, validation and transport |
| Evaluation and synthetic | Versioned scenes, independent truth, metrics and report |
| Web app | Editing, presentation, accessible status and history |

CV-01 had no commits or remote when inspected. Each local copy is independently owned by CV-02. The hashes below identify the source at the time of copying. Later adaptations are described by subsystem in this guide.

| Source in retail-footfall | SHA-256 at copy | CV-02 destination | Changes |
| --- | --- | --- | --- |
| backend/tests/test_decode.py | a097c2880b290b11a42ef8bedcddd628b4be0b092aa2cc69cdf4f9ffe22160f1 | backend/tests/test_decode.py | Package, slug or development port adapted at M0 |
| backend/tests/test_tracker.py | 5f5aeb54e9062aa101a165083e906b5c678c2a6d123dde308d7dad5bbd3c0c74 | backend/tests/test_tracker.py | Package, slug or development port adapted at M0 |
| backend/tests/test_geometry.py | 0934623819a927e8cf8d74849e71078e1c89a61f7c260be8427cc8482282101e | backend/tests/test_geometry.py | Package, slug or development port adapted at M0 |
| backend/tests/test_yolox.py | 00317828a1410da90bbecee460e25020deb4cb0276dbf956e76137f76a8ea78a | backend/tests/test_yolox.py | Package, slug or development port adapted at M0 |
| backend/tests/test_secret_scan.py | db65fcf99d5f343de26f952b605d663425b1ceaad50cb814b19d7c1ab983bee6 | backend/tests/test_secret_scan.py | Copied unchanged at M0 |
| .editorconfig | d3c747e0dcfa19d418e665ab3861daf4e58326f7f16530bc3ede6397d5494eac | .editorconfig | Copied unchanged at M0 |
| .gitattributes | eae1a8ba5258b6d48f94ff0d1f1e37e173949d95316ce3bd71a910a99cf20042 | .gitattributes | Copied unchanged at M0 |
| .gitignore | 8c95e95c8f32e306758b6f36e083b06fb947b06b951340b632d0a2e18f160a5c | .gitignore | Copied unchanged at M0 |
| .env.example | a033f7741ca8897b30c0ce3169095bd74f16aa9503484946a7ce4b8cea5dfa8a | .env.example | Package, slug or development port adapted at M0 |
| .github/workflows/ci.yml | e5cd6e9dbd42d0ea1a7169640259e5e4c5eeb87d1e7f2f62915e51fc22443b9d | .github/workflows/ci.yml | Copied unchanged at M0 |
| backend/pyproject.toml | 9db65c4cc0553c803866cab6ae2d7e208cad3c4453b83485806ec8aca573ac83 | backend/pyproject.toml | Package, slug or development port adapted at M0 |
| backend/requirements.lock.txt | a8514fd3f72877100f365a7d011748c7675f823eeb512002eb0357904b3afc0b | backend/requirements.lock.txt | Copied unchanged at M0 |
| package.json | 707a40a3b4024c29ff7e4da59cf38eaad25d6bf106f78fbef159ad4b8825d1ef | package.json | Package, slug or development port adapted at M0 |
| package-lock.json | 8629434ff990b69aa3b2b578852fa118a7c8461fa5aae413043c45f1c4ef01fe | package-lock.json | Package, slug or development port adapted at M0 |
| eslint.config.js | d589f9641e253ada90a84e7912dca9d111c25d3dfa7d0c1fc818a87b6e95ed70 | eslint.config.js | Copied unchanged at M0 |
| tsconfig.json | 0092070e668ca45fd7a42bb9d1642ae6c69445d4e3c9d3a61bbbee0f5b1bcf05 | tsconfig.json | Copied unchanged at M0 |
| vite.config.ts | e23323828f56be86744e4fa92d395e81b99cadd2806a7dbebc286361dcb4afb7 | vite.config.ts | Package, slug or development port adapted at M0 |
| playwright.config.ts | f6ccf41428215e01ec392efc006858b83606cee49f2cb5ae81656d055edcfcf8 | playwright.config.ts | Package, slug or development port adapted at M0 |
| index.html | 76b09cb733a4358c37c8b3ba23c2ea68faba8cc747a819eca3c69118d301355f | index.html | Package, slug or development port adapted at M0 |
| backend/src/footfall/__init__.py | 1770d0526f7e4eb6d040444cea01ea80349b9358894ed88993defb8bccb82265 | backend/src/queue_analytics/__init__.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/settings.py | 4dfb766a068e006d7a6abd58ee852205d4fb6e088b0c3308d739db127573ecd9 | backend/src/queue_analytics/settings.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/logging_setup.py | 706ef7348d7aa7bbd3596bff39dca61e562f78a31aaa58359b68bbff722ff68f | backend/src/queue_analytics/logging_setup.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/version.py | e9e481b0fd77681603f016806ccf6162c3d2f2df7b59224334a9b43115b6f6d2 | backend/src/queue_analytics/version.py | Copied unchanged at M0 |
| backend/src/footfall/catalog.py | 04b66692e6578f6f716b709879ae92e834165e2e5d5d16e0c681741b91d2b302 | backend/src/queue_analytics/catalog.py | Copied unchanged at M0 |
| backend/src/footfall/api/__init__.py | 674c08b9d32a142f529e86f7000a591aaef2fb7107a3fe14e547da26bf90e61d | backend/src/queue_analytics/api/__init__.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/api/guard.py | c263ea65eaa8ccc8e8833e54a123b5ab4fe30f62b3a4a4b3ad73248b03f5ee25 | backend/src/queue_analytics/api/guard.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/api/errors.py | 0d4ddfd8b112571e74417b4757d5f21241c597ed233c6c9506696424acc78677 | backend/src/queue_analytics/api/errors.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/store/__init__.py | a0377ebaa05aedb2b8b1c23d4862649bc1a1699288e9edfa8a5a03bce69099af | backend/src/queue_analytics/store/__init__.py | Copied unchanged at M0 |
| backend/src/footfall/store/db.py | 7d63256229da00862f3a24be7d34e88ff0ad069ecef4c7e97525799051ccb990 | backend/src/queue_analytics/store/db.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/store/backup.py | 176c5f739258d7093a5a0d33bd0b87d30ef698dfa8846fc231badcbcc46a7699 | backend/src/queue_analytics/store/backup.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/domain/__init__.py | 91b08e2e0f48a772dccb2d20ce0babb5d0932107a548d67c20797bb734f10f0b | backend/src/queue_analytics/domain/__init__.py | Copied unchanged at M0 |
| backend/src/footfall/domain/geometry.py | e543495dd414e864595b016203f46b753a14990b935bda1af6aef3c6a5579624 | backend/src/queue_analytics/domain/geometry.py | Copied unchanged at M0 |
| backend/src/footfall/synthetic/__init__.py | 63533cc400a72ce1430ea68e2742f625079a591f929af628307ec191ac922b4b | backend/src/queue_analytics/synthetic/__init__.py | Copied unchanged at M0 |
| backend/src/footfall/synthetic/render.py | ea0e2c1776a9dcccaf3e49f4a71268d1f08f01cbce8b762f6650de2c65dd4ae3 | backend/src/queue_analytics/synthetic/render.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/evaluation/__init__.py | 91c2b37ea2e77a8959d9f812d4411049a8fcd556491da3dec1d2d5087c53298d | backend/src/queue_analytics/evaluation/__init__.py | Copied unchanged at M0 |
| backend/src/footfall/evaluation/environment.py | dd3f9c652548c4eea191bf2d265e6ee04e79688bb5334e37c609ae1ddb56600c | backend/src/queue_analytics/evaluation/environment.py | Copied unchanged at M0 |
| backend/src/footfall/vision/__init__.py | 1fae70b858d693ccde2e6ad0128a9c1180a0b22312595189929a5e7c66f0747b | backend/src/queue_analytics/vision/__init__.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/vision/decode.py | 8c438c248b81f7b1049d10566f12bb88f1f6439e17a7178454ce583a23266393 | backend/src/queue_analytics/vision/decode.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/vision/detector.py | 76fb40cfa39dad9a94a6242fc8670cf067cfe1e0e2741a76cc910269105ba708 | backend/src/queue_analytics/vision/detector.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/vision/motion.py | 6792b893642c66a17c59f8b6a775ace2c4dc6c7a601fc801f57c57e97b396a08 | backend/src/queue_analytics/vision/motion.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/vision/tracker.py | c564f63c5061f27c4de9faad9fb772eb9c8d20c8ba74b9710f52f5e7b715fa61 | backend/src/queue_analytics/vision/tracker.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/vision/types.py | b538a3d325adba76fed95a4ab0a304fe91e495b53ddcc696db15af081c621109 | backend/src/queue_analytics/vision/types.py | Package, slug or development port adapted at M0 |
| backend/src/footfall/vision/yolox.py | 76ffa9e02391a6684e10944ec5bed2f7c6584557b2ee023f1a761970f6a259f9 | backend/src/queue_analytics/vision/yolox.py | Package, slug or development port adapted at M0 |
| src/content/ContentProvider.tsx | c7af2d9a770b17f18448d9390f903d5fc29e5cbbb77793622f11ee4422bea59b | src/content/ContentProvider.tsx | Package, slug or development port adapted at M0 |
| src/content/context.ts | d3425d7c50084b4c5668743a919d7c23e0437c39830d5664da901587f153544b | src/content/context.ts | Copied unchanged at M0 |
| src/content/format.ts | 2942f726e03b58cd166ab0d9bad12a4cc1cf4f434bc56fa26937495c45092d9e | src/content/format.ts | Copied unchanged at M0 |
| src/content/loader.ts | 951d088fb18d2e0b18abc8eb3716aa3ffc5e3d0ce4f93aa87a6c3d26374cf464 | src/content/loader.ts | Package, slug or development port adapted at M0 |
| src/content/strictJson.ts | cb3c8a06bc72148446111562da1ec6b1242f80a04bd0f6e69ba189e333ca3f25 | src/content/strictJson.ts | Copied unchanged at M0 |
| src/content/types.ts | d775307fa29efacbb5c068d382d6d03cc575176d8617f92e7bbacc07a53a8643 | src/content/types.ts | Package, slug or development port adapted at M0 |
| src/content/validate.ts | 815c53bf5e9b97fc4effe5ba311865c3df0c2d7d8b7b0ad57a65c962a558f31a | src/content/validate.ts | Package, slug or development port adapted at M0 |
| src/content/content.test.ts | ce6515cdf98fcc2819208f68ee60d3c6350d29b5c60fc3b3b1c61973dcbd7405 | src/content/content.test.ts | Package, slug or development port adapted at M0 |
| src/content/keys.test.ts | ae8722409b853a3738eac02ba1f5aa45f8ea0afed79ca3a7c0b31defcca6aa28 | src/content/keys.test.ts | Package, slug or development port adapted at M0 |
| src/components/ConfirmDelete.tsx | 6b4704c36060ad01162a1aa092300770dc0aa066be0edf5b818858648740611e | src/components/ConfirmDelete.tsx | Copied unchanged at M0 |
| src/components/FreshnessBadge.tsx | 52d47fe716ff77cd85ad3e36f1790546dbc31dc63fdb8f9e4cf3306257909b4c | src/components/FreshnessBadge.tsx | Copied unchanged at M0 |
| src/components/StatusMessage.tsx | 86ef77c78b880d5a977b18bebf93f35dc1683dd4bf6e6eeeb90635734b1e1368 | src/components/StatusMessage.tsx | Copied unchanged at M0 |
| src/components/LoadFailure.tsx | f1515d2a36cf922313aca94ed9ecb138db035c45713a80013b275227a263f244 | src/components/LoadFailure.tsx | Copied unchanged at M0 |
| src/components/Kpi.tsx | 63e6fdee265d98f2a8190a333ddc771758b38a3b0717107b72fa6b753d08076f | src/components/Kpi.tsx | Copied unchanged at M0 |
| src/components/TableScroll.tsx | 72e553128bca16e5b3431dbcf194b1a3196bf61609e31706260c74e783c79c17 | src/components/TableScroll.tsx | Copied unchanged at M0 |
| src/components/MainNav.tsx | e3b62cdc09436b3104a80834a0139285e77bf066d2fc1483de69cdf6e584d340 | src/components/MainNav.tsx | Copied unchanged at M0 |
| src/components/LanguagePicker.tsx | 25d5b969e406588aa9353de23e6f28e083975d4064918bf374c9efd17e579d31 | src/components/LanguagePicker.tsx | Copied unchanged at M0 |
| src/lib/useResource.ts | 5ddcec3e3da8c379f5a229946139115f8a745f863a47cc9008002ca4ab4ac149 | src/lib/useResource.ts | Copied unchanged at M0 |
| src/lib/useSummary.ts | 1c3b595678896611156fe5e92d9d1adbd3228ef9b18779b3b1397e8376f45cd8 | src/lib/useSummary.ts | Copied unchanged at M0 |
| src/lib/followSummary.ts | 52ee7c9570a4ba0bf05f2634cc1888d94060f272b9205226c86cf956a75d3b23 | src/lib/followSummary.ts | Copied unchanged at M0 |
| src/lib/time.ts | 897fe06f8d86a49ab83b8364907e25f99664c4b6e68d30b468d53bd4cea08100 | src/lib/time.ts | Copied unchanged at M0 |
| src/lib/time.test.ts | ff6142564cb7ce4e7045bd8e0903c2b36298985561ff63df334dce834b968332 | src/lib/time.test.ts | Copied unchanged at M0 |
| src/lib/errorText.ts | 54da4fddfa31032994888fdae8a63d697f47a6cda92fc9a8da3c0d1fd17f7515 | src/lib/errorText.ts | Copied unchanged at M0 |
| src/api/transport.ts | 04f1e4e3fcb8bc10dd2fce34358b79e8e53e8bb1b953e10b1cb43cd2fbf572b1 | src/api/transport.ts | Copied unchanged at M0 |
| src/test/setup.ts | 2d1459ee8dd57ba1dbed33416ae0421a96d4cf7ba96ebb488bf52ebded22b8c9 | src/test/setup.ts | Copied unchanged at M0 |
| src/test/helpers.tsx | ec51c20704915b33c1f49b7e98ceb297bbfc0b00594c993927b01ad134e4a8db | src/test/helpers.tsx | Package, slug or development port adapted at M0 |
| src/styles/tokens.css | ddab7334880e95c4c77ba16a90498dafcf740cae0b96f0ec550459b37070362e | src/styles/tokens.css | Copied unchanged at M0 |
| src/styles/base.css | 6fd7d051a77ab5ca854e155a96185820b13c849c544f0013dabacdc6e108288b | src/styles/base.css | Copied unchanged at M0 |
| tools/check.mjs | a3f89dc7cdde8c38608fc9a3716f5990525ef58a662dfc4d95a07b81488b5f7a | tools/check.mjs | Copied unchanged at M0 |
| tools/fetch_model.py | 6d6dedcdd28f4ff870c44bfabc119bb8de8d5d698fe991c7f1776089beaba666 | tools/fetch_model.py | Package, slug or development port adapted at M0 |
| tools/run-python.mjs | 84ebfb608e2450130027cc5cf16d660e26b7fe1ddd08b643f8c7e91750b28014 | tools/run-python.mjs | Copied unchanged at M0 |
| tools/scan_secrets.py | be1e144e419e0b3f28ceed1ee895d18625f0759fb2bf40a449fff1a3f0b43bd8 | tools/scan_secrets.py | Copied unchanged at M0 |
| tests/unit/diagrams.test.ts | 4f22e818b0fda2c40d5da56e146d827492904f3a858a389ccfd58b6fa21a21d4 | tests/unit/diagrams.test.ts | Copied unchanged at M0 |
| tests/unit/scenarios.test.ts | a9ef5f3cad50ce51a73d80ac9f20a375bc73e5bc4b2f1e7591cf7d131fb9c49c | tests/unit/scenarios.test.ts | Copied unchanged at M0 |
| tests/e2e/helpers.ts | 8d52673041b8e3b88a40bef2ee17069cac98adb6a86c12ff2dbf048b27b55496 | tests/e2e/helpers.ts | Copied unchanged at M0 |
| models/object_detection_yolox_2022nov.onnx | c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063 | models/object_detection_yolox_2022nov.onnx | Pinned external artifact, local ignored copy only, unchanged |

## 5. Platform adapters

Browser workspace. Initial verification target Windows 11 and Edge. Check 320, 390, 768 and 1440 CSS px, portrait and landscape sizing, keyboard, mouse, touch targets, 200% text, light/dark and reduced motion. Edge 157 and Firefox/Safari parity require separate evidence. Clips and inference remain local after dependency setup.

## 6. Screens and navigation

Queue setup opens the synthetic clip preview with polygon and directed line. Run view presents estimated length, joins, departures and dwell sample sizes with last data time and a pausable preview. History shows a chart, equivalent table and aggregate export. Evaluation compares scripted truth and accepts independent audited corrections. Privacy explains data and deletion.

## 7. Flows

Choose scene, edit, save, run, pause preview or stop, review outcomes, evaluate, export, delete. A run holds the original config version. Conflicts show reload while preserving unsaved edits. A stopped, interrupted or degraded source never fabricates zero. Resume validates the same sample and snapshot. Wrong model or clip produces a stable error.

```mermaid
stateDiagram-v2
    [*] --> RUNNING
    RUNNING --> COMPLETED: final frame
    RUNNING --> STOPPED: operator stop
    RUNNING --> FAILED: model or clip failure
    RUNNING --> INTERRUPTED: server loss
    INTERRUPTED --> RUNNING: deterministic replay
```

## 8. Domain and persistence

Candidate inside/outside points require consecutive observations beyond a boundary band. A qualified member can reach the till only by crossing the directed finite line from its approach side. A side exit is left unserved. A missing member is lost. Dwell summarizes only observed joins with evidence of reaching the till. Track identity stays in memory, or is replaced by stable event dedupe keys tied to the run; keys do not expose track numbers. Store event batches and latest sample in the same transaction.

## 9. API contracts

`/api/v1/queues` uses versioned create/list/read/PATCH/delete. Strong ETag is required for PATCH. `/api/v1/queue-runs` starts a run with queue and clip IDs. Per-run endpoints provide stop, resume, summary, timeline with from/to, events paginated, SSE, preview, aggregate CSV and evaluation. Validation failures use 422, current version conflicts 412, precondition required 428, active/delete conflict 409, overload 429, and sanitized JSON errors include a correlation ID. Health endpoints distinguish liveness and readiness. The API tests exercise these contracts through the real local ASGI app and SQLite.

## 10. Native integration

N/A. Source-run local web application.

## 11. Privacy, security and egress

Single operator on loopback. Catalog allowlist and bounded verified decode. Browser host, origin and Fetch Metadata guard, bounded JSON, restrictive CSP, sanitized errors and formula-safe CSV. No remote clip path, upload route or proxy in the synthetic profile. Data register: generated video read locally, annotated sample preview held in memory, aggregate windows and audit history retained in local SQLite, backup copied locally only on command. Optional hash-verified model fetch runs only when invoked. No raw frames, faces, demographic attributes, employee analytics or track IDs in exports. See [dataset register](dataset-register.md).

## 12. Design and accessibility

Discovery on 2026-11-18:

| Reference | Pattern and application |
| --- | --- |
| [Grafana time series](https://grafana.com/docs/grafana/latest/visualizations/panels-visualizations/visualizations/time-series/) | Time profile first for trends, equivalent table for exact estimates. Use sparse local drawing and skip the library and third-party assets. |
| [PatternFly alerts](https://www.patternfly.org/components/alert/design-guidelines/) | Inline persistent status near affected data, with a text label and reason. Avoid transient stale warnings and avoid copying assets. |
| [W3C APG spinbutton](https://www.w3.org/WAI/ARIA/apg/patterns/spinbutton/) | Direct coordinate editing and keyboard adjustment without hijacking editing keys. Use native form controls and original styling. |

A KPI-first dashboard is compact but gives calibration little room. A clip-first workspace keeps the scene and estimates together with dedicated sections for editing and history. Choose the latter with clear estimate and freshness labels beside the numbers. Reference patterns only, no reference code or assets reused. Visual acceptance includes contrast, visible focus, 44 px targets where practical, chart/table parity, keyboard vertex edits, and 320 px reflow.

## 13. Evaluation

Hold out entire scenes. Measure standing-still visibility first at fixed intervals, comparing MOG2 with frozen learning and a fixed background. Report queue MAE sampled at 1 second with valid sample coverage, join/departure confusion by outcome, dwell absolute error on matched completions, detector precision/recall, track switches and fragments, p50/p95 per-frame latency. Compare raw versus smoothed membership, ROI shifts/shrink, confidence and restart. Pre-register new sealed scenes only after freezing counting hashes. Run sealed once without subsequent tuning. Timing target 12 fps on CPU and p95 below the 83 ms frame period for the classical path, with no throughput claim before measurement.


### Observed findings

- **Tuning.** The orderly clip gave length MAE zero with adaptive, frozen and reference motion. On the stationary clip, adaptive MOG2 scored 1.2174 people MAE, versus 0.7391 for frozen and fixed reference. The frozen detector produced 2 joins and 2 till arrivals, with one ambiguous lost track. It remains the default because it retained more evidence with lower measured per-frame cost than the reference on this scene.
- **Held out.** For the default, dense overlaps scored 0.6667 people MAE. The dim, small clip scored 0.0714 and the clip starting occupied scored 0.3333. Heavy noise produced 0 usable one-second samples out of 15. The reported zero MAE on other held-out scenes applies only to usable observations. In particular, the covered scene contributed 11 of 15 samples.
- **Development.** Both variants measured 0.000 people MAE over their usable points. Correcting exposure increased usability from 16/21 to 20/21, recovered the till arrival and preserved one eligible 14.583 s dwell sample. Both returned the exact length on the 16 shared points. [Paired results](../evaluation/results/exposure-development/results.md).
- **Sealed.** `sealed_staggered` measured 0.4444 over 18/19 usable points, `sealed_exposure` 1.125 over 8/17, and `sealed_interrupted` 0.4000 over 15/18. Exposure drift is a serious synthetic failure. The one-time freeze marker, frozen source hashes, manifest and observations live under `evaluation/results/sealed`. The seal shares the renderer and author with earlier scenes. Its role is to prevent within-build tuning on the results.
- **ROI and confidence.** On the tuning stationary clip, single-frame membership without the band also measured 0.7391. Moving the ROI right by 3% gave 0.7826, shrinking it 10% gave 1.6304, and requiring a detector score of .75 gave 1.6522. Confidence filtering can discard true actors. The tuning and held-out reports separate scene geometry and occlusion effects.
- **Pretrained comparison.** With the same every-fourth-frame schedule on the tuning stationary scene, frozen motion measured 0.8372 MAE and 3.842 ms p95, versus 1.6809 and 188.416 ms for YOLOX-s. Approximate-box recall was 56.5% vs 1.2%. All timings are CPU detect/track/count for that sample. Queue truth is authored floor geometry. Detection precision and recall use a 0.30 IoU threshold with approximate boxes. Detectable actors outside the viewport and obstruction are excluded. Overlap makes those boxes uncertain.
- **Restart.** The app rebuilds state from the first clip frame using the same detector and geometry, skipping checkpointed indices. SQLite's unique transition ID and transaction enforce the commit boundary. The crash journey compares final stored event outcomes and counts with the expected orderly run.

[Baseline and sweeps](../evaluation/results/results.md) · [Sealed](../evaluation/results/sealed/results.md) · [Pretrained comparison](../evaluation/results/model-comparison/results.md). Error reports include missed and extra outcomes, completed dwell errors, track fragments, ID changes, usable sample proportion and p50/p95. They exclude decode, SQLite and preview render from timed processing.


## 14. Build, test and release

Fresh repo initialized on main, no remote. Copy dependency locks and use frozen install. Local scenario checks, Ruff, mypy, ESLint, strict TS, coverage and Edge. Hosted CI is unrun. There is no native delivery profile or hosted release.

## 15. Requirements traceability

| Capability | Owner | Status | Evidence or risk |
| --- | --- | --- | --- |
| M0 intake, provenance and test/evaluation plan | docs | Verified | This guide, dataset register, scenario catalogue |
| M1 geometry and transitions | domain | Verified | Test-first engine fixtures |
| M2 recorded clips and first measurements | vision/evaluation | Verified on synthetic clips | Stationary absorption is highest risk |
| M3 REST/SSE and editor | API and React | Verified in Edge | Conflicts, stale states, defensive and accessibility tests |
| M4 replay, retention, annotations and sealed evidence | service/store/evaluation | Verified in the stated scope | Kill-process browser journey and isolated backup/restore |
| M5 closeout | docs | Evidence collected locally | Screenshots, measurements, case study and gates |

## 16. Dated checks

2026-11-18 America/Chicago. The required 35,827-byte rulebook was read explicitly through section 22 and copied byte-identically. Local config raises the requested budget to 65,536 bytes for future sessions. Automatic loading in a fresh trusted session has not been observed. Python 3.13.15, Node 22.13.1, npm 10.9.2, Git 2.47.1 Windows were checked. QA and evaluation are pending.

### Final checks on 2026-11-18 (America/Chicago)

Windows 11, Python 3.13.15, Node 22.13.1, npm 10.9.2 and Edge 157.0.4341.60. Uncommitted local `main` with no remote. Synthetic inputs only.

| Check | Command or method | Result | Notes |
| --- | --- | --- | --- |
| Full gate | `npm.cmd run check -- --e2e` | PASS | Ruff, mypy strict, ESLint, TypeScript, Vite, coverage, scanner, mutation checks and built Edge journeys. |
| Final repeat under load | `node tools/check-under-load.mjs` | PASS | Same gate with eight task-owned CPU workers. 139 Python, 77 web and 8 Edge tests passed. |
| Coverage | The two full gate commands above | PASS | Python statements/lines 96.89%, branches 90.28%, combined 95.80%, engine and event store 100% statements and branches. Web statements 96.09%, branches 90.25%, functions 92.40%, lines 97.33% in the final repeat. |
| User scenarios and diagram parser | Included in Vitest | PASS | 37 written, all 36 automatable scenarios have passing tagged tests. One manual screen-reader scenario is pending. Mermaid parsed four document blocks and rejected invalid controls. |
| QA pass against the built app | Edge tests plus isolated HTTP checks, including max simultaneous SSE subscriptions | PASS | Browser stale in under nine seconds, same committed join event ID after resume, final 2 joins / 2 till arrivals / 4 transition rows. Fourth SSE stream accepted, fifth rejected with 429. [QA scenarios](test-scenarios.md). |
| Targeted safety regressions | `npm.cmd run test:mutations` | PASS | Five tests caught their isolated mutations. Actual frozen files were not changed. |
| Secrets | `npm.cmd run scan:secrets` plus scanner unit tests | PASS | Zero findings in the actual tree with synthetic positives and negatives. Git history is empty. |
| Dependency checks | `npm.cmd audit --omit=dev --json`, `npm.cmd audit --json`, OSV querybatch for the 36 pinned PyPI packages | PASS for production npm and Python | Zero findings in both. Full npm audit reported 14 dev-tool advisories, 8 high and 6 moderate, through glob processing in Vite, Vitest and typescript-eslint. Open. Native runtimes were identified, but not independently audited for patch currency. |
| Lighthouse mobile lab | Lighthouse 13.6.0, headless Edge, initial view on a private loopback port | PASS for the lab exercise | Performance 100, accessibility 100, best practices 96. LCP 765 ms, CLS 0.026, TBT 1.5 ms. Remaining DevTools issue class was CSP, with no detail supplied. [Lab JSON](lighthouse-lab.json). Field measurements are unrun. |
| CPU vision evaluation | `node tools/run-python.mjs -m queue_analytics.evaluation.experiments --sweeps`, sealed and model-comparison commands in section 13 artifacts | PASS for execution | Ten base scenes and three sealed. Metrics and failures are disclosed separately. No retuning on sealed scenes. |
| Hosted workflow and manual release checks | GitHub, physical devices, reader | SKIPPED | No remote or publication. Physical and manual evidence remains pending. |

The strongest failure is exposure drift on the sealed split. The app reports the usable portion alongside error, refuses to extrapolate through a blocked feed, and keeps lost observations out of completed dwell. This application is ready for owner review in the stated local scope.

### Development follow-up on 2026-11-27 (America/Chicago)

Windows 11, Edge 158.0.4370.45, Node 22.13.1, npm 10.9.2 and Python 3.13.15. Git reported an unborn local `main` with no remote. All changes and tracking for this follow-up stay in CV-02.

| Capability | Acceptance and evidence | Remaining risk |
| --- | --- | --- |
| Exposure correction | Both variants used the same 21 scheduled points. The candidate recovered four observations with zero error at those points. Comparison JSON includes the clip and source hashes, expected lengths and unavailable reasons. The ten files under the historical sealed evidence directory matched their pre-work SHA-256 digests. [Paired report](../evaluation/results/exposure-development/results.md). | Development result from one synthetic scene. Requires a fresh freeze and new sealed scenes for independent evidence. |
| Stationary membership, loss and dwell | Edge History showed two stationary members at each second from 0:07 through 0:12. The run stored two joins, one lost track and one till arrival. Only the till arrival carried dwell. The engine fixture confirmed that an initially visible track can reach the till without adding dwell, and an incomplete track cannot add dwell. | Scripted ground truth and single synthetic camera geometry. |
| Keyboard and recovery | The built Edge journey moved, added and removed polygon vertices using the keyboard and saved the queue. A separate browser journey killed the API process during a live run. The page showed Stale within nine seconds and resumed against the same database. The original join ID survived and the run ended with exactly two join rows and two till-arrival rows. | Edge on Windows 11. |
| Narrator | A polite status region now carries the freshness state. Narrator read geometry controls and values, recent usable frames at start and resume, the stale description on reconnection and “The clip reached its end.” [Speech Recap observations](test-scenarios.md#a11y-03-with-narrator-and-edge). | Speech for the automatic silence notice still needs manual confirmation. |
| Demo | The built loopback workspace runs the local demo with the included clips. [Walkthrough](guide.md). | The developer's narrated recording, teach-backs and sign-off are pending. |

The sample generator produced 11 registered clips. The complete `npm.cmd run check -- --e2e` gate passed with 141 Python, 77 web and 9 Edge tests. Python line coverage was 96.98% and branch coverage was 90.24%. All five guard mutations were caught. The initial Edge run exposed an ambiguous test selector that matched both the detector and its confidence field. The exposure journey passed after selecting the detector by its exact combobox role and name.

## 17. Limits

No evidence of real-world accuracy, camera support, GPU acceleration, physical device or production readiness. The learning checkpoints are human gates. The owner has not chosen a project license.

## 18. Extension rules

New media needs rights and consent review. Counting changes require new sealed scenes. Keep corrections separate from counter outputs and preserve old config snapshots. Do not expose the loopback service publicly without separate authorization and a verified identity design.

## 19. Closeout checklist

Scope is the local synthetic profile. PASS refers to observed evidence in this repository. Review readiness leaves the human learning and sign-off gates pending.

| Program definition of done | Result | Evidence or disposition |
| --- | --- | --- |
| Scope | PASS | M0–M5 local synthetic profile, estimator and evaluation workflow in sections 1 and 15. A new authorization is required for real footage or cameras. |
| Build and run | PASS | Frozen installs, generated catalogue, TypeScript/Vite output and real loopback serving in the Edge tests. |
| Functional and scenario checks | PASS | Catalogue enforcement, engine, SQL and API probes, real process failure and recovery, E2E tests. Section 16. |
| Coverage | PASS | Separate frontend metrics and Python lines and branches meet 90%. The engine and event store meet 95%. Python function coverage is unavailable in Coverage.py. |
| Security and privacy | PASS | Host/origin/fetch guards, bounded requests and sample selection, formula protection, tests, mutation controls and scanner positive controls. No tenant layer in this profile. |
| Computer vision evaluation | PASS | Scene splits, registered rights, bounded inputs and disclosed synthetic errors in section 13. |
| Queue or transaction backend evaluation | N/A | This is the CV project. Local replay, durability and idempotence are independently checked. |
| UI and accessibility | PASS for automated scope | Edge keyboard editing, axe at 320/390/768/1440 px, dark mode and 200% text. Narrator has partial evidence and physical device checks are open. |
| Performance | PASS | Synthetic CPU latency by scene and a Lighthouse lab check. Field and GPU results are SKIPPED. |
| Documentation | PASS | README, architecture and diagrams, guide, real screenshots, model card and evidence. Narrated demo is SKIPPED for the developer. |
| Learning | BLOCKED | Six developer teach-backs PENDING. Read the exercises in [learning.md](learning.md). |
| Repository integrity | PASS | Independent repository, verified rules and provenance, scanner audited tree. History N/A before first commit. |
| Project closeout | PASS | This matrix, dated checks, branch status and documented known limits. |
| Human sign-off | BLOCKED | Owner review pending. The November 27 workspace assignment authorizes parallel local work across the CV apps. |

| CV extension section 9 | Result | Evidence or disposition |
| --- | --- | --- |
| README journey, privacy, licenses, samples, screenshots, limits | PASS | [README](../README.md) and [guide](guide.md). |
| Architecture, inference sequence, decisions, API/event contracts | PASS | Sections 2–11 and the guide. The actual Mermaid blocks passed the parser. |
| Versioned evaluation fixtures, results and failure analysis | PASS | Section 13 and the split result files. |
| Decode, domain boundaries, recovery, numerical output and applicable identity tests | PASS | Scenario suite. Multiuser authorization is N/A in the local-only profile. |
| Performance budgets with measured device and software | PASS | Section 13. CPU measurements only. |
| Model card, dataset manifest and model provenance | PASS | [Model card](model-card.md), [dataset register](dataset-register.md), frozen results. |
| Applicable states | PASS | Empty, loading, unavailable, paused, complete, error, stale and recovery; camera permission states are N/A. |
| Privacy boundaries | PASS | Bounded streams and request sizes, no arbitrary uploads, verified local catalogue and guarded loopback. Security certification is outside scope. |
| Honest manual, mobile and browser status | PASS | Edge emulated sizes checked. Narrator observations and gaps are recorded. Physical hardware and other browsers SKIPPED. |

| CV-02 specification acceptance | Result | Evidence or disposition |
| --- | --- | --- |
| Join, leave and ambiguous lost state | PASS | MEM-02 through MEM-08, backend deterministic fixtures. |
| Edge noise and unstable ROI behavior | PASS | MEM-01 and LEN-01 plus smoothing and ROI shift/shrink experiments. |
| Reject invalid polygons and lines | PASS | CFG-02, CFG-03, API guard and mutation tests. |
| Reproducible annotated evaluation and actual disclosed errors | PASS | Ten base scenes and three once-consumed sealed scenes, separate results in section 13. |
| Responsive and keyboard UI | PASS | A11Y-01, A11Y-02, real Edge suite. |
| Only claim reaching the till when the crossing supports it | PASS | MEM-03/MEM-04 crossing fixtures, UI copy and label contracts. |
| Screenshot, diagram, limitations and learning note | PASS | Guide, screenshot directory, diagram parser, sections 13 and 17, M0–M5 exercises. |

Unrun or outside the profile: hosted CI, real media, camera permissions, GPU, cross-browser and physical devices, NVDA, field Web Vitals, and narrated walkthrough. The remaining Narrator check is listed in the scenario catalogue. Dependency advisories remain on development tooling only. The single local operator should use one server process per data folder. Replay is verified within this version; before accepting replay across a future counting change, store the algorithm version in each run snapshot and enforce compatibility.
