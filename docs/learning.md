# CV-02 learning checkpoints

| Milestone | Concept and minimal exercise | Comparison, experiment and evidence | Teach-back | Human gate |
| --- | --- | --- | --- | --- |
| M0 | Draw two queue polygons on paper and mark the directed till line. Make a table of known in/out positions. | Compare center and foot anchors. Hypothesis: bottom-center fits floor boundaries better. See [the evaluation results](architecture.md#13-evaluation) for the completed scene comparisons. | Why would identical box centers belong to different sides when their feet differ? | PENDING |
| M1 | Follow the ray-casting and consecutive observations in the engine. Compare one edge brush with a stable join. | Deterministic tests hold membership while a person stays inside for three minutes. | Why can an initially visible member reach the till without a completed dwell observation? | PENDING |
| M2 | On the tuning stationary clip, compare adaptive MAE 1.2174 with frozen and fixed reference MAE 0.7391. Inspect the stationary timeline around the disappearance. | The queue length estimate improves with frozen learning, but the stopped actor is still incompletely observed. | Why does freezing help somebody standing still, and when would the initial image become a bad reference? | PENDING |

| Later milestone | Exercise and evidence | Teach-back | Human gate |
| --- | --- | --- | --- |
| M3 | Edit the same geometry in two browser tabs. The version tag makes the second writer refresh and reapply its changes. Then point to the version retained by the run. | Why does a geometry edit affect future runs only? | PENDING |
| M4 | Watch the badge after stopping the server. Contrast full replay with a hypothetical short rewind that would lose the learned background and in-progress track state. Inspect the event IDs before and after. | Why can deterministic replay rebuild state without inserting duplicate transitions? What changes for a live camera? | PENDING |
| M5 | Explain why frozen motion helped stationary subjects yet failed on exposure drift. Show exposure drift's usable sample count alongside its MAE. | What can you learn from a sealed failure without tuning the current build on it? | PENDING |

Study the [stationary comparison](../evaluation/results/model-comparison/results.md) and the [sealed report](../evaluation/results/sealed/results.md) together. The teaching walkthrough and developer narration have yet to be produced.

**Exposure drift follow-up · PENDING.** Trace the median tile ratio and agreement gate, then compare seconds 16–19 in the development report. Explain why the baseline and candidate tie on error while only one can report the till arrival. Identify the observations that make that track eligible for dwell and why the second track contributes none. [Detector](../backend/src/queue_analytics/vision/exposure.py) · [Paired results](../evaluation/results/exposure-development/results.md) · [Membership and dwell rules](../backend/src/queue_analytics/domain/engine.py).
