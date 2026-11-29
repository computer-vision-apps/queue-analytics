# Understand, run and test Queue Analytics

A polygon tells the engine where people wait. A directed finite line indicates arrival at the till. The detector estimates where a person is and the tracker links boxes across frames. The engine uses the bottom-center of each box plus a two-frame confirmation to handle edge jitter.

| Term | How to read it |
| --- | --- |
| Dwell estimate | Clip time between a witnessed join and the accepted till crossing. Median and p90 include the sample count. |
| Lost | Contact ended before a qualifying departure. |
| Freshness | Recent usable frames are Live. A stale or unknown reading does not describe a current queue length. Final means end of clip. |
| Detector confidence | A model score. Its magnitude does not give a probability that a queue count is correct. |
| Evaluation split | Tune on tuning scenes, report held-out results separately, freeze before authoring sealed scenes. |

Run the commands in the [README](../README.md) in PowerShell. Generate the catalogue before starting the API. Open `127.0.0.1:8020` and use Ctrl+C in the server terminal to stop it. If that port is busy, set `QUEUE_ANALYTICS_PORT` to a free loopback port when serving the built app.

```mermaid
sequenceDiagram
    actor Analyst
    participant Web as Browser
    participant API as Local API
    participant Worker as CPU pipeline
    participant DB as SQLite
    Analyst->>Web: Set queue and directed line
    Web->>API: Save version
    API->>DB: Save queue
    Web->>API: Start run
    API->>Worker: Verify clip and replay frames
    loop Frames
        Worker->>DB: Save progress and events atomically
        API-->>Web: Send a summary
    end
    Analyst->>Web: Review estimates and annotate errors
```

1. **Queue setup** (CFG-01–05, A11Y-02). Choose a synthetic clip. Drag vertices or edit the X/Y percentages. Add or remove points. Reverse the till direction if necessary. Name the queue and save. ![Queue setup](screenshots/queue-setup.png)
2. **Monitor** (RUN-01–04, OV-01–04). Choose a speed, start, pause the annotated view and read the two clocks. The orderly scene should produce two joins and two till arrivals. ![Finished run](screenshots/monitor.png)
3. **History** (HIS-01–02). Choose a run. Compare chart and table, then download aggregates.
4. **Evaluation** (EVA-01–02). Examine the benchmark by split. Compare scripted and estimated events, add a missed join or different outcome with a reason, then revise it to see the audit history. ![Evaluation](screenshots/evaluation.png)
5. **Privacy and limits** (SEC-01–03). Review local storage. To remove a queue or completed run, use a confirmed delete.

Run `npm.cmd run check` for gates. Run the full Edge journey with `npm.cmd run test:e2e`. Use `npm.cmd run test -- -t OV-03` for a single browser-side state check or `node tools/run-python.mjs -m pytest backend/tests -k covered -q` for the obstruction fixture. Repeat the editing workflow using only the keyboard and check with NVDA or Narrator. Real devices and screen readers need manual evidence.

If the local server is killed, wait for Stale, restart using the same data folder and choose **Resume run**. Check that the final totals match an uninterrupted run. If samples are unavailable run `npm.cmd run samples` and restart. If the optional detector is unavailable, choose frozen motion or use `node tools/run-python.mjs tools/fetch_model.py` to get the verified ONNX.

For the exposure demo, start **Gradual exposure drift** with **Frozen motion with exposure correction** and the default geometry. At 4× speed, the clip takes about five seconds. Use History to show two stationary queue members at 0:07–0:12. The Monitor records two joins, one lost track and one till arrival with a qualifying dwell sample. A separate run using **Frozen motion** leaves four one-second observations unavailable and misses the till arrival. The developer's narrated recording is pending. [Paired results](../evaluation/results/exposure-development/results.md).

Back up and restore locally:

```powershell
node tools/run-python.mjs -m queue_analytics.store.backup backup --db data/queue-analytics.db --to backups/research.db
node tools/run-python.mjs -m queue_analytics.store.backup verify backups/research.db
node tools/run-python.mjs -m queue_analytics.store.backup restore --from backups/research.db --db data/queue-analytics.db --overwrite
```

Stop the app before restoring. A replaced backup target is kept with a `.previous` suffix. Deleting app history does not delete your backups.
