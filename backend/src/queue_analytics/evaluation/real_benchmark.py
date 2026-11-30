"""Real-clip benchmark across {motion, reference, yolox} x {greedy, sort, bytetrack} on frozen splits."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import motmetrics as mm  # type: ignore[import-untyped]

from queue_analytics.domain.engine import Frame, Observation, Outcome, QueueEngine, QueueRules, Transition
from queue_analytics.domain.geometry import EntrySide, OrientedLine, Point
from queue_analytics.domain.summary import estimate_wait, observed_dwell
from queue_analytics.evaluation.environment import describe
from queue_analytics.evaluation.mot_eval import load_mot17_truth, summarize_accumulator, update_accumulator
from queue_analytics.settings import Settings
from queue_analytics.vision.decode import iter_frames, probe_video
from queue_analytics.vision.pipeline import detection_confidence, detector_for, latency_summary, tracker_for
from queue_analytics.vision.types import Box, Detection, FrameDetections, VideoFrame

_DEFAULT_DETECTORS = ("motion", "reference", "yolox")
_DEFAULT_TRACKERS = ("greedy", "sort", "bytetrack")
_MATCH_WINDOW_SECONDS = 2.0
_DEFAULT_CONFIDENCE = 0.30
_OUTCOMES = ("ENTERED_QUEUE", "REACHED_SERVICE", "LEFT_UNSERVED")


@dataclass(frozen=True, slots=True)
class CachedPass:
    frames: list[VideoFrame]
    detections: list[FrameDetections]
    det_ms: list[float]


@dataclass(frozen=True, slots=True)
class ComboSpec:
    detector_name: str
    tracker_name: str
    mot_truth: Any | None
    stride: int


def _fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f}"


def _precision_recall(tp: int, fp: int, fn: int) -> tuple[float | None, float | None]:
    precision = round(tp / (tp + fp), 4) if (tp + fp) > 0 else None
    recall = round(tp / (tp + fn), 4) if (tp + fn) > 0 else None
    return precision, recall


def _match_events(
    predicted: Sequence[Transition], truth_events: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    remaining = set(range(len(truth_events)))
    tp: dict[str, int] = dict.fromkeys(_OUTCOMES, 0)
    fp: dict[str, int] = dict.fromkeys(_OUTCOMES, 0)
    fn: dict[str, int] = dict.fromkeys(_OUTCOMES, 0)
    dwell_errors: list[float] = []

    for ev in predicted:
        name = str(ev.outcome)
        if name not in tp:
            continue
        candidates = sorted(
            (abs(float(truth_events[idx]["seconds"]) - ev.seconds), idx)
            for idx in remaining
            if truth_events[idx]["outcome"] == name
        )
        if not candidates or candidates[0][0] > _MATCH_WINDOW_SECONDS:
            fp[name] += 1
            continue
        _, matched_idx = candidates[0]
        remaining.remove(matched_idx)
        tp[name] += 1
        true_dwell = truth_events[matched_idx].get("dwell")
        if true_dwell is not None and ev.dwell is not None:
            dwell_errors.append(abs(float(true_dwell) - ev.dwell))

    for idx in remaining:
        out = str(truth_events[idx]["outcome"])
        if out in fn:
            fn[out] += 1

    per_outcome = {}
    for outcome in _OUTCOMES:
        p, r = _precision_recall(tp[outcome], fp[outcome], fn[outcome])
        per_outcome[outcome] = {"tp": tp[outcome], "fp": fp[outcome], "fn": fn[outcome], "precision": p, "recall": r}

    return {
        "events": per_outcome,
        "dwellMaeSeconds": round(statistics.mean(dwell_errors), 3) if dwell_errors else None,
        "dwellMatched": len(dwell_errors),
    }


def _wait_errors(
    truth_events: Sequence[dict[str, Any]], second_lengths: dict[int, int], join_times: list[float]
) -> tuple[float | None, float | None, int]:
    wait_abs_err: list[float] = []
    wait_signed_err: list[float] = []
    for ev in truth_events:
        true_dwell = ev.get("dwell")
        if ev.get("outcome") != "REACHED_SERVICE" or true_dwell is None:
            continue
        est_len = second_lengths.get(int(float(ev["seconds"])))
        wait = estimate_wait("live", est_len, float(ev["seconds"]), join_times, window_seconds=60.0)
        if wait.wait_seconds is not None:
            diff = wait.wait_seconds - float(true_dwell)
            wait_abs_err.append(abs(diff))
            wait_signed_err.append(diff)
    return (
        round(statistics.mean(wait_abs_err), 3) if wait_abs_err else None,
        round(statistics.mean(wait_signed_err), 3) if wait_signed_err else None,
        len(wait_abs_err),
    )


def _run_detector_pass(
    clip: dict[str, Any], video_path: Path, detector_name: str, settings: Settings, *, stride: int
) -> CachedPass:
    info = probe_video(video_path, settings.video_limits)
    start_frame = int(float(clip.get("startSeconds", 0.0)) * info.fps)
    end_seconds = float(clip.get("endSeconds", info.duration_s))
    score = (
        detection_confidence(_DEFAULT_CONFIDENCE, tracker_name="bytetrack")
        if detector_name == "yolox"
        else _DEFAULT_CONFIDENCE
    )
    detector = detector_for(detector_name, settings.model_path, score)
    frames: list[VideoFrame] = []
    detections: list[FrameDetections] = []
    det_ms: list[float] = []
    for frame in iter_frames(video_path, settings.video_limits, start=start_frame, stride=stride):
        if frame.media_seconds > end_seconds + 0.25:
            break
        t0 = time.perf_counter()
        detected = detector.detect(frame)
        det_ms.append(1_000.0 * (time.perf_counter() - t0))
        frames.append(frame)
        detections.append(detected)
    return CachedPass(frames=frames, detections=detections, det_ms=det_ms)


def _clip_rules(clip: dict[str, Any]) -> QueueRules:
    polygon = tuple(Point(x, y) for x, y in clip["polygon"])
    ex = clip["exitLine"]
    line = OrientedLine(Point(*ex["a"]), Point(*ex["b"]), EntrySide(ex["serviceSide"]))
    return QueueRules(polygon, line)


@dataclass(slots=True)
class _ComboAccum:
    spec: ComboSpec
    tracker: Any
    engine: QueueEngine
    by_second: dict[int, int]
    seen_seconds: set[int]
    length_errors: list[float]
    second_lengths: dict[int, int]
    events: list[Transition]
    step_ms: list[float]
    acc: Any | None


def _step_combo_frame(
    frame: VideoFrame, detected: FrameDetections, d_ms: float, state: _ComboAccum
) -> None:
    t0 = time.perf_counter()
    h, w = frame.image.shape[:2]
    raw: list[Detection] = (
        list(detected.detections)
        if state.spec.tracker_name == "bytetrack" or state.spec.detector_name != "yolox"
        else [d for d in detected.detections if d.confidence >= _DEFAULT_CONFIDENCE]
    )
    tracks = state.tracker.update(raw) if detected.usable else []
    obs = tuple(Observation(t.track_id, Point(t.box.foot.x / w, t.box.foot.y / h), t.confidence) for t in tracks)
    reading = state.engine.accept(Frame(frame.index, frame.media_seconds, obs, detected.usable))
    state.step_ms.append(d_ms + 1_000.0 * (time.perf_counter() - t0))
    state.events.extend(reading.events)
    sec = int(frame.media_seconds)
    if sec in state.by_second and sec not in state.seen_seconds and reading.length is not None:
        state.seen_seconds.add(sec)
        state.second_lengths[sec] = reading.length
        state.length_errors.append(abs(reading.length - state.by_second[sec]))
    mot_truth = state.spec.mot_truth
    if state.acc is not None and mot_truth is not None:
        sx, sy = w / mot_truth.width, h / mot_truth.height
        gt_rows = mot_truth.boxes_by_frame.get(frame.index, [])
        scaled_gt = [(tid, Box(b.x1 * sx, b.y1 * sy, b.x2 * sx, b.y2 * sy)) for tid, b in gt_rows]
        update_accumulator(state.acc, scaled_gt, tracks)


def _evaluate_combo(clip: dict[str, Any], cached: CachedPass, spec: ComboSpec) -> dict[str, Any]:
    tracker = tracker_for(spec.tracker_name, confidence=_DEFAULT_CONFIDENCE)
    engine = QueueEngine(_clip_rules(clip))
    acc = mm.MOTAccumulator(auto_id=True) if spec.mot_truth is not None else None
    by_second = {int(k): int(v) for k, v in clip["lengthsBySecond"].items()}
    state = _ComboAccum(spec, tracker, engine, by_second, set(), [], {}, [], [], acc)
    for frame, detected, d_ms in zip(cached.frames, cached.detections, cached.det_ms, strict=True):
        _step_combo_frame(frame, detected, d_ms, state)
    state.events.extend(engine.finish())
    matched = _match_events(state.events, clip.get("events", []))
    join_times = [e.seconds for e in state.events if e.outcome is Outcome.ENTERED_QUEUE]
    wait_mae, wait_bias, wait_samples = _wait_errors(clip.get("events", []), state.second_lengths, join_times)
    dwell = observed_dwell(state.events)
    idf1 = (
        summarize_accumulator(
            acc, spec.tracker_name, sequence=clip["id"], detector=spec.detector_name,
            stride=spec.stride, frames=len(cached.frames),
        )["idf1"]
        if acc is not None
        else None
    )
    timing = latency_summary(state.step_ms)
    return {
        "scene": clip["id"],
        "split": clip["split"],
        "source": clip["source"],
        "detector": spec.detector_name,
        "tracker": spec.tracker_name,
        "stride": spec.stride,
        "experiment": f"{spec.detector_name} + {spec.tracker_name}",
        "lengthMae": round(statistics.mean(state.length_errors), 3) if state.length_errors else None,
        "usableSamples": len(state.length_errors),
        "sampledSeconds": len(by_second),
        "events": matched["events"],
        "dwellMaeSeconds": matched["dwellMaeSeconds"],
        "observedDwell": {"samples": dwell.count, "p50Seconds": dwell.p50, "p90Seconds": dwell.p90},
        "waitMaeSeconds": wait_mae,
        "waitBiasSeconds": wait_bias,
        "waitSamples": wait_samples,
        "idf1": idf1,
        "p50Ms": timing[0] if timing else 0.0,
        "p95Ms": timing[1] if timing else 0.0,
    }


def _aggregate_combo(rows: list[dict[str, Any]], detector: str, tracker: str) -> dict[str, Any]:
    part = [r for r in rows if r["detector"] == detector and r["tracker"] == tracker]
    maes = [r["lengthMae"] for r in part if r["lengthMae"] is not None]
    dwells = [r["dwellMaeSeconds"] for r in part if r["dwellMaeSeconds"] is not None]
    wait_maes = [r["waitMaeSeconds"] for r in part if r["waitMaeSeconds"] is not None]
    wait_bias = [r["waitBiasSeconds"] for r in part if r["waitBiasSeconds"] is not None]
    idf1s = [r["idf1"] for r in part if r["idf1"] is not None]
    p50s = [r["p50Ms"] for r in part]
    p95s = [r["p95Ms"] for r in part]

    def _agg_pr(outcome: str) -> tuple[float | None, float | None]:
        tp = sum(r["events"][outcome]["tp"] for r in part)
        fp = sum(r["events"][outcome]["fp"] for r in part)
        fn = sum(r["events"][outcome]["fn"] for r in part)
        return _precision_recall(tp, fp, fn)

    join_p, join_r = _agg_pr("ENTERED_QUEUE")
    leave_p, leave_r = _agg_pr("LEFT_UNSERVED")
    till_p, till_r = _agg_pr("REACHED_SERVICE")
    return {
        "detector": detector,
        "tracker": tracker,
        "clipsEvaluated": len(part),
        "usableSeconds": sum(r["usableSamples"] for r in part),
        "totalSeconds": sum(r["sampledSeconds"] for r in part),
        "lengthMae": round(statistics.mean(maes), 3) if maes else None,
        "joinPrecision": join_p,
        "joinRecall": join_r,
        "leavePrecision": leave_p,
        "leaveRecall": leave_r,
        "tillPrecision": till_p,
        "tillRecall": till_r,
        "dwellMaeSeconds": round(statistics.mean(dwells), 3) if dwells else None,
        "waitMaeSeconds": round(statistics.mean(wait_maes), 3) if wait_maes else None,
        "waitBiasSeconds": round(statistics.mean(wait_bias), 3) if wait_bias else None,
        "idf1": round(statistics.mean(idf1s), 4) if idf1s else None,
        "p50Ms": round(statistics.mean(p50s), 2) if p50s else 0.0,
        "p95Ms": round(max(p95s), 2) if p95s else 0.0,
    }


def _to_markdown(payload: dict[str, Any]) -> str:
    env = payload["environment"]
    lines = [
        "# Real Test-Split Evaluation",
        "",
        f"CPU: {env['cpu']} ({env['logicalCores']} logical cores). Python {env['python']}, OpenCV {env['opencv']}.",
        f"Measurement UTC: {env['date']}. Frozen test split from `evaluation/real_truth.json`.",
        "",
        "## Detector by Tracker Summary (Test Split)",
        "",
        "| Detector | Tracker | Usable s | Queue MAE | Join P/R | Leave P/R | Till P/R | "
        "Dwell MAE | Wait MAE/Bias | IDF1 (MOT17) | p50/p95 ms |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in payload["matrix"]:
        lines.append(
            f"| {s['detector']} | {s['tracker']} | {s['usableSeconds']}/{s['totalSeconds']} | "
            f"{_fmt(s['lengthMae'])} | {_fmt(s['joinPrecision'])}/{_fmt(s['joinRecall'])} | "
            f"{_fmt(s['leavePrecision'])}/{_fmt(s['leaveRecall'])} | "
            f"{_fmt(s['tillPrecision'])}/{_fmt(s['tillRecall'])} | {_fmt(s['dwellMaeSeconds'])} | "
            f"{_fmt(s['waitMaeSeconds'])}/{_fmt(s['waitBiasSeconds'])} | {_fmt(s['idf1'])} | "
            f"{s['p50Ms']:.1f}/{s['p95Ms']:.1f} |"
        )
    lines.extend(["", "## Per-Clip Results", ""])
    lines.append("| Clip | Combination | Usable s | Queue MAE | Dwell MAE | Wait MAE | IDF1 | p95 ms |")
    lines.append("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for r in payload["clips"]:
        lines.append(
            f"| {r['scene']} | {r['experiment']} | {r['usableSamples']}/{r['sampledSeconds']} | "
            f"{_fmt(r['lengthMae'])} | {_fmt(r['dwellMaeSeconds'])} | {_fmt(r['waitMaeSeconds'])} | "
            f"{_fmt(r['idf1'])} | {r['p95Ms']:.1f} |"
        )
    return "\n".join(lines) + "\n"


def run_benchmark(
    truth_path: Path,
    out_dir: Path,
    *,
    split: str = "test",
    stride: int = 2,
    detectors: Sequence[str] = _DEFAULT_DETECTORS,
    root: Path | None = None,
) -> dict[str, Any]:
    workspace = root or Path.cwd()
    settings = Settings.from_env(root=workspace)
    truth_data = json.loads(truth_path.read_text(encoding="utf-8"))
    labels_zip = workspace / "data" / "mot17" / "MOT17Labels.zip"
    rows: list[dict[str, Any]] = []
    for clip in [c for c in truth_data["clips"] if c["split"] == split]:
        video_path = workspace / "data" / clip["source"] / clip["file"]
        has_mot = clip["source"] == "mot17" and labels_zip.is_file()
        mot_truth = load_mot17_truth(labels_zip, clip["id"]) if has_mot else None
        for detector_name in detectors:
            cached = _run_detector_pass(clip, video_path, detector_name, settings, stride=stride)
            for tracker_name in _DEFAULT_TRACKERS:
                rows.append(_evaluate_combo(clip, cached, ComboSpec(detector_name, tracker_name, mot_truth, stride)))

    matrix = [_aggregate_combo(rows, d, t) for d in detectors for t in _DEFAULT_TRACKERS]
    cmd = f"python -m queue_analytics.evaluation.real_benchmark --split {split} --stride {stride}"
    payload = {
        "environment": describe(workspace, cmd),
        "truthHash": hashlib.sha256(truth_path.read_bytes()).hexdigest(),
        "split": split,
        "matrix": matrix,
        "clips": rows,
        "failureGallery": [],
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "real-results.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    (out_dir / "real-results.md").write_text(_to_markdown(payload), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--truth", type=Path, default=Path("evaluation/real_truth.json"))
    parser.add_argument("--out", type=Path, default=Path("evaluation/results"))
    parser.add_argument("--split", default="test")
    parser.add_argument("--stride", type=int, default=2)
    args = parser.parse_args()
    run_benchmark(args.truth, args.out, split=args.split, stride=args.stride)


if __name__ == "__main__":
    main()
