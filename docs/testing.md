# Testing guide

All automated browser tests, scenario mappings, backend coverage gates, and manual verification steps live here.

```mermaid
flowchart LR
    A[Choose or upload a clip] --> B[Draw the queue and directed till line]
    B --> C[Save a queue and start the run]
    C --> D[Watch estimates and freshness]
    D --> E[Review overlay playback and export]
    D --> F[Stop or recover after interruption]
    F --> E
    E --> G[Compare truth and audit corrections]
```

## Running the suites

| Suite | Command | What it verifies |
| --- | --- | --- |
| Full local gate + browser E2E | `npm run check -- --e2e` | ESLint, strict TypeScript, Vite build, Vitest coverage (`>=90%`), Ruff, strict mypy, pytest coverage (`>=90%`, `>=95%` on domain & repo), secret scan, 5 mutation checks, and the Playwright suite |
| Frontend tests + coverage | `npm run test:coverage` | React UI, Zod schemas, content key parity, Mermaid diagram syntax parser, and scenario catalogue integrity |
| Backend tests (without exercises) | `npm run test:backend` | Domain geometry, engine transitions, YOLOX, SORT, ByteTrack, MOT17 metrics, uploads, demo rate limits & TTL purge, visitor isolation, idempotent creation, sample metadata |
| Exercise stubs (excluded from CI) | `node tools/run-python.mjs -m pytest -m exercise` | Student practice tests in `exercises/` (`NotImplementedError` until completed) |
| Edge end-to-end suite | `npm run test:e2e` | Built Vite bundle served by FastAPI locally on port `8021` (`8022` crash recovery, and `8020` for a demo-mode server with its own data folder) + `@axe-core/playwright` accessibility checks at `320px`, `390px`, `768px`, `1440px`, dark mode, and `200%` font scale |
| Guard mutation check | `npm run test:mutations` | Confirms 5 injected faults (polygon simplicity, membership hysteresis, SQLite event dedupe, stopped freshness, CSV formula escaping) break the test suite |

## Scenario matrix

Every automated journey test names its scenario ID in brackets (for example `[RUN-01]`), verified automatically by `tests/unit/scenarios.test.ts`. Planned or manual items never stand in for automated checks. `P1` protects correctness, privacy, or data integrity; `P2` protects workflow completion; `P3` covers polish.

### Configure

| ID | Scenario (given / when / then) | Priority | Tested by |
| --- | --- | --- | --- |
| CFG-01 | Given a square or concave polygon in the frame, when I save a valid line and queue, then it is accepted. | P1 | Engine, API, E2E |
| CFG-02 | Given a crossed, tiny, collinear, repeated or outside polygon, when I try to save, then the shape is refused. | P1 | Engine, API |
| CFG-03 | Given an invalid or degenerate service line, when I save, then the line is refused. | P1 | Engine, API |
| CFG-04 | Given parallel edits in two tabs, when both save, then only the current version succeeds and the run snapshot stays intact. | P1 | API, E2E |
| CFG-05 | Given a saved queue, when I request removal, then confirmation is required and an active run prevents deletion. | P1 | API, E2E |

### Run

| ID | Scenario (given / when / then) | Priority | Tested by |
| --- | --- | --- | --- |
| RUN-01 | Given a configured sample, when I start, then estimates follow frames to the final summary. | P1 | API, E2E |
| RUN-02 | Given a changed or unavailable clip or model, when I start, then the app explains the failure and reports no new numbers. | P1 | API, integration |
| RUN-03 | Given a running clip, when I stop twice, then no frame or departure is invented and totals remain stable. | P1 | API |
| RUN-04 | Given an active run or subscriber limit, when one more starts, then capacity is refused and existing activity continues. | P1 | API |

### Membership and length

| ID | Scenario (given / when / then) | Priority | Tested by |
| --- | --- | --- | --- |
| MEM-01 | Given edge jitter or a brief walk-through, when membership is sampled, then no join or departure appears. | P1 | Engine |
| MEM-02 | Given a stable join followed by stationary waits and shuffles, when observations continue, then one join and one member remain. | P1 | Engine, E2E |
| MEM-03 | Given a stable member, when they cross the directed finite till segment, then one reached-till event follows. | P1 | Engine |
| MEM-04 | Given a member exits another edge, a line extension or a reversed service line, when outside observations settle, then the engine reports a side exit. | P1 | Engine |
| MEM-05 | Given an ID switch, merged observation or dropped member, when the gap expires, then the original member is lost without a till claim. | P1 | Engine, E2E |
| MEM-06 | Given duplicate or out-of-order frames, when processed, then they cannot emit reverse or duplicate events. | P1 | Engine |
| MEM-07 | Given missing frames, when a track returns briefly or after a large gap, then the first can continue while the second cannot prove a crossing. | P1 | Engine |
| MEM-08 | Given a qualified member at stop or the last frame, when input ends, then a completed crossing is kept and remaining members become lost. | P1 | Engine |
| LEN-01 | Given multiple visible tracks, when a frame is accepted, then length counts qualified members with a stable reading under edge noise. | P1 | Engine |
| LEN-02 | Given no usable reading or a camera obstruction, when the view updates, then current length is unknown. | P1 | API, UI |

### Dwell

| ID | Scenario (given / when / then) | Priority | Tested by |
| --- | --- | --- | --- |
| DWL-01 | Given both completed and incomplete tracks, when I inspect dwell, then only observed joins reaching the till contribute with their sample count. | P1 | Engine, API, E2E |
| DWL-02 | Given no complete observed dwell sample, when I open the dashboard, then quantiles are missing and no prediction is displayed. | P1 | E2E |

### Live view

| ID | Scenario (given / when / then) | Priority | Tested by |
| --- | --- | --- | --- |
| OV-01 | Given a new installation or missing backend, when I open the app, then I get the next action and an honest status. | P2 | E2E |
| OV-02 | Given a running preview, when I pause the picture, then I can still read the run freshness and resume the display. | P2 | E2E |
| OV-03 | Given a live page losing updates, when six seconds pass, then it downgrades to stale without claiming empty. | P1 | UI, E2E |
| OV-04 | Given distinct clip and wall-clock times, when I inspect results, then the two are labelled and the wall time shows its zone. | P2 | E2E |

### History and evaluation

| ID | Scenario (given / when / then) | Priority | Tested by |
| --- | --- | --- | --- |
| HIS-01 | Given a run with visible and unusable periods, when I view its time range, then chart and table show the same bounded samples. | P2 | E2E, API |
| HIS-02 | Given a hostile queue name, when I export, then the CSV contains bounded aggregates and neutralizes spreadsheet formulas. | P1 | API |
| EVA-01 | Given scripted truth and measured results, when I review an evaluation, then split and environment are distinct and unknowns visible. | P1 | API, E2E |
| EVA-02 | Given a missed join or incorrect departure, when I save an annotation, then it is versioned, auditable and independent of counter events. | P1 | API, E2E |

### Reliability, privacy and accessibility

| ID | Scenario (given / when / then) | Priority | Tested by |
| --- | --- | --- | --- |
| REL-01 | Given a crash during inference, when the server restarts and I resume from the page, then exact final events and aggregates match an uninterrupted run. | P1 | Integration, E2E |
| REL-02 | Given a replayed or restored transition, when written again, then it occupies one event row. | P1 | Integration |
| REL-03 | Given a corrupt or foreign backup, when restored, then it is refused and the existing DB remains usable. | P1 | Integration |
| REL-04 | Given expired completed runs, when retention executes, then only eligible runs and their associated records are removed. | P1 | Integration |
| SEC-01 | Given a foreign host or origin, when requests target local routes, then reads or writes are denied with stable errors. | P1 | API |
| SEC-02 | Given an oversized body, incorrect content type or invalid session input, when sent, then rejection is bounded and sanitized. | P1 | API |
| SEC-03 | Given public summaries, events and exports, when read, then raw frames, track IDs and employee scoring are absent. | P1 | API, E2E |
| SEC-04 | Given two visitors on a public demo, when each uses queues, uploads, runs and exports, then neither can see, change or remove the other's. | P1 | API, E2E |
| SEC-05 | Given a missing or expired visitor session, when a saved link or request is used, then it is refused and explained, and abandoned data is removed. | P1 | API, UI, E2E |
| SEC-06 | Given server settings that cannot be verified, or uploads turned off, when a video is offered, then no file leaves the browser. | P1 | UI, E2E |
| REL-05 | Given a lost reply to a save or start, when the same intent is repeated, then one item exists, and a deliberate new start creates another. | P1 | API, E2E |
| REL-06 | Given regenerated samples with unchanged analysis output, when playback copies encode differently, then the tracked manifest is untouched and playback still verifies. | P2 | Integration |
| A11Y-01 | Given 320, 390, 768 and 1440 px, dark mode or 200% text, when completing the workflow, then the layout fits and axe passes. | P1 | E2E |
| A11Y-02 | Given the keyboard only, when adding, moving or removing vertices and saving, then I can complete the editor with visible focus. | P1 | E2E |
| A11Y-03 | Given NVDA or Narrator, when following the main journey, then control names and outcomes are announced. | P2 | **manual** |
| CON-01 | Given authored copy and failed external content, when the app loads, then validated bundled text and retry are usable. | P2 | Unit, UI |

## Manual accessibility checks

Automated `@axe-core/playwright` checks verify contrast, landmarks, and keyboard focus across breakpoints and 200% text scale. When testing `A11Y-03` manually with Windows Narrator or NVDA:

1. Verify coordinate editing via the `X (%)` and `Y (%)` spinbuttons, **Add after**, and **Remove**.
2. Verify polite live-region announcements when freshness changes from **Live** to **Stale** and when a run reaches **Clip complete**.
