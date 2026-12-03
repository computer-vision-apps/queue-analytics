"""Markdown renderer for real test-split evaluation reports."""

from __future__ import annotations

from typing import Any


def _fmt(value: float | None, *, digits: int = 3, signed: bool = False) -> str:
    if value is None:
        return "-"
    prefix = "+" if signed and value > 0 else ""
    return f"{prefix}{value:.{digits}f}"


def _summary_rows(matrix: list[dict[str, Any]]) -> list[str]:
    lines = [
        "## Detector by Tracker Summary (Pooled Observations)",
        "",
        "All percentiles (`p50`/`p95 ms`), Queue MAE, Dwell MAE, Entry Wait MAE/Bias, and MOT17 IDF1 "
        "are pooled across split observations.",
        "",
        "| Detector | Tracker | Usable s | Frames | Queue MAE | Join P/R | Till P/R | "
        "Timestamp MAE | Arrival MAE | Dwell MAE | Entry Wait MAE/Bias (Avail) | "
        "Retro Wait MAE/Bias | IDF1 | Pooled p50/p95 ms |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in matrix:
        eligible = int(row.get("entryWaitEligible", 0))
        avail = f"{row['entryWaitSamples']}/{eligible}" if eligible > 0 else "-"
        entry_mae = row.get("entryWaitMaeSeconds")
        entry_bias = row.get("entryWaitBiasSeconds")
        entry_cell = (
            f"{_fmt(entry_mae)}/{_fmt(entry_bias, signed=True)} ({avail})"
            if entry_mae is not None
            else f"- ({avail})"
        )
        retro_cell = (
            f"{_fmt(row.get('retrospectiveWaitMaeSeconds'))}/"
            f"{_fmt(row.get('retrospectiveWaitBiasSeconds'), signed=True)}"
        )
        lines.append(
            f"| {row['detector']} | {row['tracker']} | {row['usableSeconds']}/{row['totalSeconds']} | "
            f"{row.get('frameSteps', 0)} | {_fmt(row['lengthMae'])} | "
            f"{_fmt(row['joinPrecision'])}/{_fmt(row['joinRecall'])} | "
            f"{_fmt(row['tillPrecision'])}/{_fmt(row['tillRecall'])} | "
            f"{_fmt(row.get('timestampMaeSeconds'))} | {_fmt(row.get('arrivalRateMaePerMin'), digits=2)} | "
            f"{_fmt(row['dwellMaeSeconds'])} | {entry_cell} | {retro_cell} | "
            f"{_fmt(row['idf1'])} | {row['p50Ms']:.1f}/{row['p95Ms']:.1f} |"
        )
    return lines


def _provenance_rows(groups: list[dict[str, Any]]) -> list[str]:
    if not groups:
        return []
    lines = [
        "",
        "## Breakdown by Label Provenance",
        "",
        "| Source group | Combination | Usable s | Queue MAE | Till P/R | "
        "Entry Wait MAE/Bias | IDF1 | Pooled p50/p95 ms |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for g in groups:
        entry_cell = f"{_fmt(g['entryWaitMaeSeconds'])}/{_fmt(g['entryWaitBiasSeconds'], signed=True)}"
        lines.append(
            f"| {g['label']} | {g['detector']} + {g['tracker']} | {g['usableSeconds']}/{g['totalSeconds']} | "
            f"{_fmt(g['lengthMae'])} | {_fmt(g['tillPrecision'])}/{_fmt(g['tillRecall'])} | "
            f"{entry_cell} | {_fmt(g['idf1'])} | {g['p50Ms']:.1f}/{g['p95Ms']:.1f} |"
        )
    return lines


def _clip_rows(clips: list[dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "## Per-Clip Results and Denominators",
        "",
        "| Clip | Combination | Usable s | Frames | Queue MAE | Till TP/FP/FN | Ts MAE (n) | "
        "Rate Pred/Truth | Dwell MAE (n/N) | Entry Wait (n/N) | Retro Wait | IDF1 (gtBoxes) | p50/p95 ms |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in clips:
        till = r["events"]["REACHED_SERVICE"]
        till_str = f"{till['tp']}/{till['fp']}/{till['fn']}" if till.get("scored", True) else "unscored"
        ts_str = f"{_fmt(r.get('timestampMaeSeconds'))} ({r.get('timestampMatched', 0)})"
        rate_str = (
            f"{_fmt(r.get('predArrivalRatePerMin'), digits=1)}/"
            f"{_fmt(r.get('truthArrivalRatePerMin'), digits=1)}"
        )
        dwell_str = f"{_fmt(r['dwellMaeSeconds'])} ({r.get('dwellMatched', 0)}/{r.get('truthDwellSamples', 0)})"
        entry_str = (
            f"{_fmt(r.get('entryWaitMaeSeconds'))}/{_fmt(r.get('entryWaitBiasSeconds'), signed=True)} "
            f"({r.get('entryWaitSamples', 0)}/{r.get('entryWaitEligible', 0)})"
        )
        retro_str = (
            f"{_fmt(r.get('retrospectiveWaitMaeSeconds'))}/"
            f"{_fmt(r.get('retrospectiveWaitBiasSeconds'), signed=True)}"
        )
        idf1_str = f"{_fmt(r['idf1'])} ({r.get('gtDetections', 0)})" if r["idf1"] is not None else "-"
        lines.append(
            f"| {r['scene']} | {r['experiment']} | {r['usableSamples']}/{r['sampledSeconds']} | "
            f"{r.get('frameSteps', 0)} | {_fmt(r['lengthMae'])} | {till_str} | {ts_str} | {rate_str} | "
            f"{dwell_str} | {entry_str} | {retro_str} | {idf1_str} | {r['p50Ms']:.1f}/{r['p95Ms']:.1f} |"
        )
    return lines


def _gallery_rows(items: list[dict[str, str]]) -> list[str]:
    if not items:
        return []
    lines = [
        "",
        "## Failure Gallery (Cleared Frames and Original Diagram)",
        "",
        "| Case | Image | Clip | Mode | Why it fails | Metric note |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for item in items:
        lines.append(
            f"| {item['title']} | `docs/screenshots/failures/{item['image']}` | `{item['clipId']}` | "
            f"`{item['detector']} + {item['tracker']}` | {item['reason']} | {item['metricNote']} |"
        )
    return lines


def render_real_markdown(payload: dict[str, Any]) -> str:
    """Format the real test-split evaluation payload as readable Markdown tables."""
    env = payload["environment"]
    lines = [
        "# Real Test-Split Evaluation",
        "",
        f"CPU: {env['cpu']} ({env['logicalCores']} logical cores). Python {env['python']}, OpenCV {env['opencv']}.",
        f"Measurement UTC: {env['date']}. Frozen test split from `evaluation/real_truth.json`.",
        "",
        "## Label Provenance and Review Status",
        "",
        "- **Human trajectories (`MOT17-02-FRCNN`, `MOT17-04-FRCNN`):** "
        "Independent MOTChallenge bounding boxes (`IDF1`).",
        "- **Program-derived queue events (`MOT17-02-FRCNN`, `MOT17-04-FRCNN`):** "
        "Generated by running `QueueEngine` on MOT17 human tracks; independent human queue review is **pending**.",
        "- **Unchecked visual drafts (`flying_tiger_queue`, `tarragona_queue`, `minsk_queue_1`):** "
        "Author-drafted 1 s queue counts (`flying_tiger_queue` has 1 draft till mark); "
        "independent human review is **pending**.",
        "- **Absent labels:** `tarragona_queue` and `minsk_queue_1` have no event or dwell labels "
        "(`unscored` for event P/R); `flying_tiger_queue` has no join, leave, or dwell labels.",
        "",
        *_summary_rows(payload["matrix"]),
        *_provenance_rows(payload.get("provenanceBreakdown", [])),
        *_clip_rows(payload["clips"]),
        *_gallery_rows(payload.get("failureGallery", [])),
    ]
    return "\n".join(lines) + "\n"
