# Queue Analytics scenarios

```mermaid
flowchart LR
    A[Choose a synthetic clip] --> B[Draw the queue and directed till line]
    B --> C[Save a queue and start the run]
    C --> D[Watch estimates and freshness]
    D --> E[Review outcome timeline and export]
    D --> F[Stop or recover after interruption]
    F --> E
    E --> G[Compare truth and audit corrections]
```

Every automated journey test names its scenario ID. Planned layers below are not evidence of execution. P1 protects correctness, privacy or data. P2 protects task completion and understanding. P3 covers polish.

## Configure

| ID | Scenario (given / when / then) | Priority | Tested by |
| --- | --- | --- | --- |
| CFG-01 | Given a square or concave polygon in the frame, when I save a valid line and queue, then it is accepted. | P1 | Engine, API, E2E |
| CFG-02 | Given a crossed, tiny, collinear, repeated or outside polygon, when I try to save, then the shape is refused. | P1 | Engine, API |
| CFG-03 | Given an invalid or degenerate service line, when I save, then the line is refused. | P1 | Engine, API |
| CFG-04 | Given parallel edits in two tabs, when both save, then only the current version succeeds and the run snapshot stays intact. | P1 | API, E2E |
| CFG-05 | Given a saved queue, when I request removal, then confirmation is required and an active run prevents deletion. | P1 | API, E2E |

## Run

| ID | Scenario (given / when / then) | Priority | Tested by |
| --- | --- | --- | --- |
| RUN-01 | Given a configured sample, when I start, then estimates follow frames to the final summary. | P1 | API, E2E |
| RUN-02 | Given a changed or unavailable clip or model, when I start, then the app explains the failure and reports no new numbers. | P1 | API, integration |
| RUN-03 | Given a running clip, when I stop twice, then no frame or departure is invented and totals remain stable. | P1 | API |
| RUN-04 | Given an active run or subscriber limit, when one more starts, then capacity is refused and existing activity continues. | P1 | API |

## Membership and length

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

## Dwell

| ID | Scenario (given / when / then) | Priority | Tested by |
| --- | --- | --- | --- |
| DWL-01 | Given both completed and incomplete tracks, when I inspect dwell, then only observed joins reaching the till contribute with their sample count. | P1 | Engine, API, E2E |
| DWL-02 | Given no complete observed dwell sample, when I open the dashboard, then quantiles are missing and no prediction is displayed. | P1 | E2E |

## Live view

| ID | Scenario (given / when / then) | Priority | Tested by |
| --- | --- | --- | --- |
| OV-01 | Given a new installation or missing backend, when I open the app, then I get the next action and an honest status. | P2 | E2E |
| OV-02 | Given a running preview, when I pause the picture, then I can still read the run freshness and resume the display. | P2 | E2E |
| OV-03 | Given a live page losing updates, when six seconds pass, then it downgrades to stale without claiming empty. | P1 | UI, E2E |
| OV-04 | Given distinct clip and wall-clock times, when I inspect results, then the two are labelled and the wall time shows its zone. | P2 | E2E |

## History and evaluation

| ID | Scenario (given / when / then) | Priority | Tested by |
| --- | --- | --- | --- |
| HIS-01 | Given a run with visible and unusable periods, when I view its time range, then chart and table show the same bounded samples. | P2 | E2E, API |
| HIS-02 | Given a hostile queue name, when I export, then the CSV contains bounded aggregates and neutralizes spreadsheet formulas. | P1 | API |
| EVA-01 | Given scripted truth and measured results, when I review an evaluation, then split and environment are distinct and unknowns visible. | P1 | API, E2E |
| EVA-02 | Given a missed join or incorrect departure, when I save an annotation, then it is versioned, auditable and independent of counter events. | P1 | API, E2E |

## Reliability, privacy and accessibility

| ID | Scenario (given / when / then) | Priority | Tested by |
| --- | --- | --- | --- |
| REL-01 | Given a crash during inference, when the server restarts and I resume from the page, then exact final events and aggregates match an uninterrupted run. | P1 | Integration, E2E |
| REL-02 | Given a replayed or restored transition, when written again, then it occupies one event row. | P1 | Integration |
| REL-03 | Given a corrupt or foreign backup, when restored, then it is refused and the existing DB remains usable. | P1 | Integration |
| REL-04 | Given expired completed runs, when retention executes, then only eligible runs and their associated records are removed. | P1 | Integration |
| SEC-01 | Given a foreign host or origin, when requests target loopback routes, then reads or writes are denied with stable errors. | P1 | API |
| SEC-02 | Given an oversized body, incorrect content type or invalid session input, when sent, then rejection is bounded and sanitized. | P1 | API |
| SEC-03 | Given public summaries, events and exports, when read, then raw frames, track IDs and employee scoring are absent. | P1 | API, E2E |
| A11Y-01 | Given 320, 390, 768 and 1440 px, dark mode or 200% text, when completing the workflow, then the layout fits and axe passes. | P1 | E2E |
| A11Y-02 | Given the keyboard only, when adding, moving or removing vertices and saving, then I can complete the editor with visible focus. | P1 | E2E |
| A11Y-03 | Given NVDA or Narrator, when following the main journey, then control names and outcomes are announced. | P2 | **manual** |
| CON-01 | Given authored copy and failed external content, when the app loads, then validated bundled text and retry are usable. | P2 | Unit, UI |

## QA pass

### Running-app QA on 2026-11-18

Built Vite assets were served from FastAPI with fresh isolated SQLite files on loopback. Edge ran the main workflow, two tabs, an injection-like queue name treated as text, keyboard vertex add/move/remove, four widths, dark mode and 200% text. The owned server on port 8022 was terminated with the page open, restarted and resumed from the page. Its warning became Stale inside nine seconds, with two joins, two till arrivals and four stored events after recovery.

| Severity | Expected | Observed and fixed | Scenario |
| --- | --- | --- | --- |
| High | Queue run endpoints register at startup | The first contract probes failed because a nested FastAPI router registered empty paths without its prefix. Each subrouter now receives the prefix when included. | RUN-01, CFG-01 |
| High | Joins can be stored without dwell | Real SQLite refused the first join because a nullable dwell check still evaluated false on a join. The initial schema now accepts NULL and constrains any numeric dwell to a till outcome. | RUN-01, DWL-01 |
| High | A stale-state test detects a stopped feed reported as live | The first mutation escaped because the stop test cancelled before a usable frame. The scenario now waits for a usable observation and catches the mutation. | RUN-03, OV-03 |
| Medium | Landmarks follow heading hierarchy | Lighthouse flagged headings jumping from H1 to H3. The main panels now use H2. | A11Y-01 |
| Low | The browser gets a local app icon | Lighthouse observed a missing resource in the initial view. A local icon removed the console error. | OV-01 |

The API probes check normalized coordinates and validation, invalid time zone, stale and absent version tags, active deletion, absent model, missing/tampered samples, run and SSE admission (four accepted, fifth 429), bounded history, annotation revisions and limit, content types, streamed body limits, formula-safe export, sanitized errors and loopback host/origin restrictions. Observations and annotations use separate stores. The screen-reader scenario A11Y-03 is manual and pending. See the dated checks and closeout in the architecture guide for exact test evidence.

### Running-app QA on 2026-11-27

| Scenario | Observation |
| --- | --- |
| A11Y-02 | Edge moved, added and removed polygon vertices with the keyboard and saved the queue. |
| MEM-02, MEM-05, DWL-01 | Edge History held two members at each second from 0:07 to 0:12 during exposure drift. The completed run recorded two joins, followed by LOST and then a separate till arrival. Only the till arrival carried dwell. |
| OV-03, REL-01 | The page stayed open during a server process kill. It showed Stale within nine seconds. Resuming the run preserved the original join ID and finished with four events, two joins and two till arrivals. |

The original freshness badge conveyed state visually. Narrator did not announce the Live or Clip complete transitions after resuming the baseline build. The focused UI regression confirmed the missing status role. The badge now exposes its changing description in a polite live region, with transport messages outside that region.

#### A11Y-03 with Narrator and Edge

Verified from the Windows Narrator Speech Recap with Narrator 10.0.26100.10075 and Edge 158.0.4370.45. The app was served locally with an isolated database. [Microsoft Speech Recap instructions](https://support.microsoft.com/en-us/accessibility/windows/narrator/chapter-2-narrator-basics).

| Step | Captured announcement |
| --- | --- |
| Keyboard geometry | “Vertex 1 group, X (%), spin button, 24, minimum 0 and maximum 100, Required”, then “24.01” after Arrow Up. Tab read “Y (%), spin button, 53, minimum 0 and maximum 100, Required”. The editing controls read “Add after, button”, “Remove, button” and “Save queue, button”. |
| Start | “Start counting, button”, “Start counting disabled” and “Recent usable frames are arriving.” |
| Reconnection after server loss | “The last reading cannot describe the current scene.” During the outage Edge showed Stale, a dash for current length and the last recorded join count. |
| Resume | “Resume run, button”, “Resume run disabled” and “Recent usable frames are arriving.” |
| Clip completion | “The clip reached its end.” Captured in a repeat after the interrupted run resumed. |

A11Y-03 is partially verified. The client-side status changed to Stale with “This page has stopped receiving updates.” in Edge. That phrase could not be isolated in Speech Recap because desktop focus shifted during the retry. Repeat the outage announcement with the app kept in the foreground.
