# Queue Analytics user guide

This guide walks through every workflow in the workspace using the controls shown on screen. You draw the waiting area and till line, run CPU person detection and tracking, inspect playback overlays, and compare results against human annotations.

```mermaid
sequenceDiagram
    actor Operator
    participant UI as Browser workspace
    participant API as Backend API
    participant Pipeline as CPU detector + tracker
    participant DB as SQLite store
    Operator->>UI: Upload clip or pick source
    UI->>API: Stream video for header and probe checks
    API-->>UI: First usable frame preview
    Operator->>UI: Draw polygon and directed till line, then save
    UI->>API: Save versioned queue configuration
    API->>DB: Store configuration
    Operator->>UI: Click Start counting
    loop Sampled frames
        Pipeline->>DB: Save window counts and transitions atomically
        Pipeline-->>UI: Live summary and ephemeral overlay boxes
    end
    Operator->>UI: Inspect playback overlay, history CSV, or Evaluation
```

## 1. Adding a video

**What it does:** Lets you upload your own `.mp4` or `.webm` store clip or pick a built-in clip from the catalog. Before you choose a file, the page says where it goes and how long it is kept. The file control appears only after the server has confirmed that uploads are allowed; if the settings cannot be read, select **Check settings again**. A public demo accepts uploads only when its operator turned them on.
**When to use it:** Start here whenever you want to measure a new checkout camera angle or test the tracker on sample footage.
**How to use it:**
1. Open the **Queue setup** tab.
2. Under **Upload local clip (.mp4 or .webm)**, choose a local video file (or pick an existing entry from **Clip source**).
3. Wait for the **Checking and loading uploaded clip…** message to complete.
**What you see:** The canvas automatically resizes to your video's aspect ratio and displays the first bright frame (`Queue setup` preview). If **Public demo notice** appears at the top, your queues, runs and uploads are visible to this browser only. Uploads and finished runs expire within 30 minutes, and queue setups last until the session ends.
**How it works:** The server streams bytes to temporary storage up to the size cap, checks container magic bytes and OpenCV metadata via [`backend/src/queue_analytics/vision/uploads.py`](../backend/src/queue_analytics/vision/uploads.py), and skips black fade-in frames using [`first_usable_frame`](../backend/src/queue_analytics/vision/uploads.py).
**Limits:** Clips exceeding container size, resolution (`1920x1080`), or demo duration limits are rejected before processing, and dark-only videos with no valid frames return an error.

**Demo sessions:** A public demo gives each browser its own session, shared by its tabs. After 30 idle minutes the session ends: the page says so, starts a new one, and a saved link to an earlier run reports that it is no longer available. Select **Clear selection** to continue. If a save or start is interrupted, repeating it after a reload opens the first result instead of making a second one.

## 2. Drawing the queue area and till line

**What it does:** Defines the polygon where shoppers stand in line and the directed finite line segment where they reach service at the till.
**When to use it:** Set up a queue for your own clip or when the camera angle or lane layout changes. **Try demo** on the Monitor starts Orderly checkout with its saved-in-code preset.
**How to use it:**
1. In **Queue setup**, drag vertex handles on the preview image or type numbers into each vertex's **X (%)** and **Y (%)** fields.
2. Use **Add after** and **Remove** beside any vertex to reshape L-shaped or curved queues.
3. Drag **Service start** and **Service end** endpoints across the counter mouth, and click **Reverse service direction** if the arrow points away from the till.
4. Confirm **Detector**. Orderly checkout defaults to adaptive motion and uploaded videos default to YOLOX-s. Open **Advanced settings** if you need to adjust the tracker, confidence, NMS, frame stride, or arrival-rate window, then select **Save queue**.
**What you see:** A translucent green polygon highlights the waiting area and an amber arrow shows the crossing direction. ![Queue setup screenshot](screenshots/queue-setup.png)
**How it works:** Saved vertices stay in normalized `[0, 1]` coordinates checked for polygon simplicity and minimum area inside [`backend/src/queue_analytics/domain/region.py`](../backend/src/queue_analytics/domain/region.py).
**Limits:** Self-intersecting polygons, degenerate zero-length lines, or boundaries leaving most people's feet outside the ROI fail validation or miss joins.

## 3. Running and monitoring a queue

**What it does:** Executes frame-by-frame person detection and tracking while streaming live counts and health indicators to your browser.
**When to use it:** Run a clip after saving a queue configuration to measure queue length and departures over time.
**How to use it:**
1. Open the **Monitor** tab and choose your configuration in **Queue configuration**.
2. Select a **Playback speed** (`1×` to `32×`) and click **Start counting**.
3. Click **Pause picture** to freeze the live snapshot JPEG, **Resume picture** to continue viewing snapshots, **Stop run** to halt early, or **Resume run** if a server restart leaves the run interrupted.
**What you see:** Freshness badges (**Live**, **Stale**, **Unknown**, **Final**), wall-clock time in your queue's time zone, elapsed clip time, **CPU frame processing time** (`p50` and `p95` ms), and the latest annotated preview image. ![Monitor dashboard screenshot](screenshots/monitor.png)
**How it works:** A bounded background thread runs YOLOX-s (`onnxruntime`) or background subtraction (`Motion`/`Reference`), tracks detections with ByteTrack/SORT, checkpoints progress to SQLite, and pushes updates over Server-Sent Events via [`backend/src/queue_analytics/service/runner.py`](../backend/src/queue_analytics/service/runner.py).
**Limits:** If no usable reading arrives within the stale threshold (or camera feed is covered/shaking), freshness turns **Stale** instead of repeating old numbers as zero.

## 4. Watching the overlay playback

**What it does:** Replays the clip synchronized with per-frame detection boxes, ephemeral track IDs, queue polygon, till line, and event markers.
**When to use it:** Inspect why the counter added a join, dropped an occluded shopper, or missed a till crossing.
**How to use it:**
1. Scroll to **Overlay playback** on the **Monitor** tab once frames finish processing.
2. Click **Play overlay** / **Pause overlay**, step with **Back 0.5 s** / **Forward 0.5 s**, or drag the time scrubber and click any **Event markers on timeline** button (`J`, `S`, `E`, `L`).
3. Toggle **Show track boxes** or adjust **Playback rate** (`0.5×`–`2×`), or inspect the **Timeline events and track counts** table directly below.
**What you see:** Hatched green boxes labeled `#id IN` mark shoppers currently counted in the queue; dashed gold boxes mark nearby tracks outside the polygon.
**How it works:** [`src/features/OverlayPlayer.tsx`](../src/features/OverlayPlayer.tsx) synchronizes an HTML `<video>` element playing your clip with an HTML `<canvas>` redrawing the ephemeral in-memory frames returned by `/api/v1/queue-runs/{id}/overlay`.
**Limits:** Overlay boxes and track IDs stay only in memory up to your configured session retention (maximum 30 minutes in demo mode) and disappear once the server restarts or expires them.

## 5. Queue length, joins, leaves, and observed dwell

**What it does:** Reports how many people currently stand in the queue (`L`), how many entered, reached the till, left early by another edge, or disappeared mid-track, plus median and `p90` observed dwell times.
**When to use it:** Track queue buildup and completed customer dwell durations for runs where both entry and till exit happen inside the clip.
**How to use it:**
1. Read **Run estimates** on the **Monitor** tab while the run is active or after **Clip complete**.
2. Check **Observed dwell median estimate** and **Observed dwell p90 estimate** alongside **Completed track samples**.
**What you see:** Large numeric tiles with blank (`—`) placeholders whenever a reading or dwell sample is unavailable.
**How it works:** [`backend/src/queue_analytics/domain/engine.py`](../backend/src/queue_analytics/domain/engine.py) maps each track's foot point (`bottom-center` of bounding box) across a hysteresis band; two consecutive frames inside trigger `ENTERED_QUEUE` only after being seen outside, crossing the directed till segment triggers `REACHED_SERVICE` with exact dwell time, and leaving elsewhere triggers `LEFT_UNSERVED`.
**Limits:** People already standing in the polygon on frame 0 do not contribute a join timestamp to observed dwell, and tracks broken by heavy occlusion record **Estimated lost tracks** without claiming a till arrival.

## 6. Estimated wait (Little's law)

**What it does:** Displays `W ≈ L / λ` as **Estimated wait (Little's law)** beside observed dwell, showing the current queue length divided by your rolling join rate.
**When to use it:** Useful for quick steady-state wait estimates while a live queue flows continuously and few people have completed the full line yet.
**How to use it:**
1. Set **Arrival-rate window (seconds)** (`10`–`600`, default `60` s) when saving the queue in **Queue setup**.
2. View **Estimated wait (Little's law)** and the **Rolling arrival rate** line under **Run estimates** on **Monitor**.
**What you see:** Estimated wait in seconds or an explanation of the missing evidence. Observed dwell covers only the time between a recorded join and till arrival on the same track.
**How it works:** [`forecast_wait`](../backend/src/queue_analytics/domain/summary.py) uses observations through the query time. It requires a fresh headcount, at least two observed joins and two till arrivals in the window, at most one event of imbalance, and at least 0.5 joins/minute.
**Limits:** Till arrivals indicate geometry crossings. Departures, lost tracks, and missed detections can make the forecast uncertain even when the guard permits an estimate. The Evaluation tab includes the historical benchmark under the earlier forecast policy.

## 7. History chart, table, and CSV export

**What it does:** Visualizes second-by-second queue length over clip time alongside an identical numeric table and downloadable CSV summary.
**When to use it:** Audit spikes, inspect unreadable windows, or analyze queue counts outside the app.
**How to use it:**
1. Switch to the **History** tab and pick a run under **Run**.
2. Inspect the bar chart or scroll the table row-by-row (`Confidence`, `Joins`, `Reached till`, `Side exits`, `Lost`).
3. Click **Download aggregate CSV** to save `queue-analytics.csv`.
**What you see:** Blank cells denote interrupted or rejected frames (never filled with zeros), and formula-like queue names are prefix-quoted in CSV cells.
**How it works:** Aggregates come from SQLite `queue_aggregate_windows` and CSV serialization escapes leading formula characters inside [`backend/src/queue_analytics/api/runs.py`](../backend/src/queue_analytics/api/runs.py).
**Limits:** CSV exports contain only aggregate second-by-second counts—never track IDs, bounding boxes, or individual timestamps.

## 8. Annotating a clip

**What it does:** Lets you load a local video in the browser, record exact second-by-second headcount truth, and save append-only event revisions (`Joined queue`, `Reached till`, `Left by another edge`, `Unresolved track loss`) separate from the counter's predictions, including a blind-review workflow with exportable templates.
**When to use it:** Build independent evaluation labels for new camera angles without seeing model predictions, or document why the counter missed an event.
**How to use it:**
1. Open the **Evaluation** tab, pick a run under **Run**, and scroll to **Review annotations** and **Per-second queue length truth**.
2. Optionally check **Blind review mode (hide predictions and scripted truth)**, enter **Reviewer name (optional)** (`actor` / `annotator`), or click **Download run blind template (JSON)** (`GET /api/v1/evaluation/blind-export?run_id={id}`) to capture offline blind labels without predictions.
3. Select a local clip in **Local video for review (stays in browser)** and step using **Back 1 s** / **Forward 1 s**, or press keyboard shortcuts **`J`** (**Mark join**), **`L`** (**Mark side exit**), and **`T`** (**Mark till arrival**).
4. Enter **Observed queue length** and click **Save second count**, or record an event reason and click **Save annotation** (or **Revise annotation** to add an immutable revision).
**What you see:** Saved per-second lengths listed chronologically (showing custom reviewer names when set) and versioned revision notes (`Revision 1`, `Revision 2`, ...), while scripted events and counter predictions stay hidden when **Blind review mode** is checked.
**How it works:** Local HTML video never leaves your browser in the annotation viewer; structured timestamp counts (`annotator`), versioned notes (`actor`), and run/split blind JSON exports use separate SQLite tables and read-only clip geometry via [`backend/src/queue_analytics/api/evaluation.py`](../backend/src/queue_analytics/api/evaluation.py).
**Limits:** Annotations stay separate from automated predictions and do not automatically overwrite `evaluation/real_truth.json` or re-score historical charts.

## 9. Evaluation page and failure examples

**What it does:** Displays the held-out real test-split matrix and provenance split (`MOT17` derived vs `Wikimedia` drafts) alongside pixelated real failure screenshots and an original scale/surge schematic, clearly separated from synthetic regression fixtures.
**When to use it:** Check measured accuracy, event P/R, event timing error, arrival-rate error, dwell error, entry-time vs retrospective Little's law wait error, IDF1, and pooled CPU runtime before picking a detector/tracker combination.
**How to use it:**
1. Open the **Evaluation** tab without needing an active run selected.
2. Read the **Label provenance** banner (`MOT17` boxes with derived events vs unchecked `Wikimedia` 1 s drafts; human queue review `pending`) and optionally click **Download test-split blind template (JSON)**.
3. Compare rows in **Real-world test-split evaluation** (`Frames`, `Usable (s)`, `Queue MAE`, `Join P / R`, `Till P / R`, `Event time MAE (s)`, `Arrival MAE (/min)`, `Dwell MAE (s)`, `Entry wait MAE / bias (Avail)`, `Retro wait MAE / bias`, `IDF1`, `p50 / p95 ms`), inspect **Provenance split (MOT17 derived vs Wikimedia draft)**, and review the four **Real failure gallery** cards directly underneath.
4. Scroll further down to inspect **Synthetic regression fixtures (not real-world accuracy)** if verifying software regression checks.
**What you see:** Pooled real evaluation tables (`YOLOX + ByteTrack` at `6.77` Queue MAE, `1.00 / 0.71` Till P/R, `0.13 s` Dwell MAE, `38.0 s` entry wait MAE across `9/9` completed entrants, `0.502` MOT17 IDF1), pixelated real failure frames plus schematic diagram, and separate synthetic fixture metrics. ![Evaluation tab screenshot](screenshots/evaluation.png)
**How it works:** [`backend/src/queue_analytics/evaluation/real_benchmark.py`](../backend/src/queue_analytics/evaluation/real_benchmark.py) and [`failure_gallery.py`](../backend/src/queue_analytics/evaluation/failure_gallery.py) write `evaluation/results/real-results.json` and pixelate heads before serving via `/api/v1/evaluation/results`, `/api/v1/evaluation/blind-export`, and `/api/v1/evaluation/failures/{filename}`.
**Limits:** Static benchmark files reflect the frozen held-out test split and CPU hardware listed in the report header rather than every future store layout, and independent human queue review remains **pending**.

## 10. Deleting runs, queues, and local backups

**What it does:** Permanently removes completed runs, deletes unused queue configurations, and supports clean offline SQLite backup and restore.
**When to use it:** Clear old test runs or snapshot your local SQLite database before experiments.
**How to use it:**
1. On **Monitor**, select the run and click **Delete run** -> **Confirm deletion** (disabled/refused while **Run in progress**).
2. On **Queue setup**, select a queue with no active runs and click **Delete queue** -> **Confirm deletion**.
3. To back up or restore your SQLite database while the server is stopped:
   ```powershell
   node tools/run-python.mjs -m queue_analytics.store.backup backup --db data/queue-analytics.db --to backups/local.db
   node tools/run-python.mjs -m queue_analytics.store.backup verify backups/local.db
   node tools/run-python.mjs -m queue_analytics.store.backup restore --from backups/local.db --db data/queue-analytics.db --overwrite
   ```
**What you see:** Deleted items disappear immediately (along with any demo upload file referenced only by that deleted run), while manual backups keep a `.previous` rollback copy when overwritten.
**How it works:** Cascading foreign keys remove related transitions and timelines in [`backend/src/queue_analytics/store/repo.py`](../backend/src/queue_analytics/store/repo.py), and [`backup.py`](../backend/src/queue_analytics/store/backup.py) uses SQLite online backup APIs with integrity checks.
**Limits:** Deleting a queue removes all of its runs and annotations permanently, and restoring a backup requires stopping the API server first.
