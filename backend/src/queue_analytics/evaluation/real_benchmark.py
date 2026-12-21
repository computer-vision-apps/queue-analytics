"""Real-clip benchmark across {motion, reference, yolox} x {greedy, sort, bytetrack} on frozen splits."""

from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import math
import statistics
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import motmetrics as mm  # type: ignore[import-untyped]

from queue_analytics.domain.engine import Frame, Observation, Outcome, QueueEngine, QueueRules, Transition
from queue_analytics.domain.geometry import EntrySide, OrientedLine, Point
from queue_analytics.domain.summary import WaitEstimate, WaitHistory, estimate_wait, forecast_wait, observed_dwell
from queue_analytics.evaluation.environment import describe
from queue_analytics.evaluation.failure_gallery import catalog_entries
from queue_analytics.evaluation.mot_eval import load_mot17_truth, summarize_accumulator, update_accumulator
from queue_analytics.evaluation.real_report import render_real_markdown
from queue_analytics.settings import Settings
from queue_analytics.vision.decode import iter_frames, probe_video
from queue_analytics.vision.pipeline import detection_confidence, detector_for, latency_summary, tracker_for
from queue_analytics.vision.types import Box, Detection, FrameDetections, VideoFrame

_DEFAULT_DETECTORS = ("motion", "reference", "yolox")
_DEFAULT_TRACKERS = ("greedy", "sort", "bytetrack")
_MATCH_WINDOW_SECONDS = 2.0
_DEFAULT_CONFIDENCE = 0.30
_OUTCOMES = ("ENTERED_QUEUE", "REACHED_SERVICE", "LEFT_UNSERVED")
_PRIVATE_CLIP_KEYS = frozenset(
    {
        "stepMs",
        "lengthErrors",
        "dwellErrors",
        "dwellSignedErrors",
        "timestampAbsErrors",
        "timestampSignedErrors",
        "tillTimestampAbsErrors",
        "entryWaitAbsErrors",
        "entryWaitSignedErrors",
        "retroWaitAbsErrors",
        "retroWaitSignedErrors",
        "motAcc",
    }
)
_to_markdown = render_real_markdown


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


@dataclass(slots=True)
class _ComboAccum:
    spec: ComboSpec
    tracker: Any
    engine: QueueEngine
    by_second: dict[int, int]
    seen_seconds: set[int]
    length_errors: list[float]
    second_lengths: dict[int, int]
    readings: list[tuple[float, int]]
    events: list[Transition]
    step_ms: list[float]
    acc: Any | None


@dataclass(slots=True)
class _MatchState:
    remaining: set[int]
    tp: dict[str, int]
    fp: dict[str, int]
    fn: dict[str, int]
    dwell_abs: list[float]
    dwell_signed: list[float]
    ts_abs: list[float]
    ts_signed: list[float]
    till_ts_abs: list[float]


def _precision_recall(tp: int, fp: int, fn: int) -> tuple[float | None, float | None]:
    precision = round(tp / (tp + fp), 4) if (tp + fp) > 0 else None
    recall = round(tp / (tp + fn), 4) if (tp + fn) > 0 else None
    return precision, recall


def _clip_provenance(clip: dict[str, Any]) -> dict[str, Any]:
    explicit = clip.get("labelProvenance")
    if isinstance(explicit, dict):
        return dict(explicit)
    is_mot = clip.get("source") == "mot17"
    events = clip.get("events", [])
    has_reach = any(ev.get("outcome") == "REACHED_SERVICE" for ev in events)
    has_dwell = any(ev.get("dwell") is not None for ev in events)
    return {
        "trajectories": "human_mot17" if is_mot else "absent",
        "queueLengths": "derived_from_human_tracks" if is_mot else "author_visual_draft",
        "events": "derived_from_human_tracks" if is_mot else ("author_visual_draft_partial" if events else "absent"),
        "eventsAnnotated": is_mot,
        "tillAnnotated": is_mot or has_reach,
        "dwellAnnotated": is_mot or has_dwell,
        "humanQueueReview": "pending",
    }


def _match_events(
    predicted: Sequence[Transition],
    truth_events: Sequence[dict[str, Any]],
    *,
    annotated_outcomes: frozenset[str] | None = None,
) -> dict[str, Any]:
    allowed = frozenset(_OUTCOMES) if annotated_outcomes is None else annotated_outcomes
    state = _MatchState(
        remaining={idx for idx, ev in enumerate(truth_events) if ev.get("outcome") in allowed},
        tp=dict.fromkeys(_OUTCOMES, 0),
        fp=dict.fromkeys(_OUTCOMES, 0),
        fn=dict.fromkeys(_OUTCOMES, 0),
        dwell_abs=[],
        dwell_signed=[],
        ts_abs=[],
        ts_signed=[],
        till_ts_abs=[],
    )
    for ev in predicted:
        _record_event_match(ev, truth_events, allowed, state)
    for idx in state.remaining:
        state.fn[str(truth_events[idx]["outcome"])] += 1
    return _finalize_matches(state, truth_events, allowed)


def _record_event_match(
    ev: Transition, truth_events: Sequence[dict[str, Any]], allowed: frozenset[str], state: _MatchState
) -> None:
    name = str(ev.outcome)
    if name not in allowed:
        return
    candidates = sorted(
        (abs(float(truth_events[idx]["seconds"]) - ev.seconds), idx)
        for idx in state.remaining
        if truth_events[idx]["outcome"] == name
    )
    if not candidates or candidates[0][0] > _MATCH_WINDOW_SECONDS:
        state.fp[name] += 1
        return
    delta_abs, matched_idx = candidates[0]
    state.remaining.remove(matched_idx)
    state.tp[name] += 1
    state.ts_abs.append(delta_abs)
    state.ts_signed.append(ev.seconds - float(truth_events[matched_idx]["seconds"]))
    if name == "REACHED_SERVICE":
        state.till_ts_abs.append(delta_abs)
    true_dwell = truth_events[matched_idx].get("dwell")
    if true_dwell is not None and ev.dwell is not None:
        state.dwell_abs.append(abs(float(true_dwell) - ev.dwell))
        state.dwell_signed.append(ev.dwell - float(true_dwell))


def _finalize_matches(
    state: _MatchState, truth_events: Sequence[dict[str, Any]], allowed: frozenset[str]
) -> dict[str, Any]:
    per_outcome: dict[str, dict[str, Any]] = {}
    for outcome in _OUTCOMES:
        if outcome not in allowed:
            per_outcome[outcome] = {"tp": 0, "fp": 0, "fn": 0, "precision": None, "recall": None, "scored": False}
            continue
        p, r = _precision_recall(state.tp[outcome], state.fp[outcome], state.fn[outcome])
        per_outcome[outcome] = {
            "tp": state.tp[outcome], "fp": state.fp[outcome], "fn": state.fn[outcome],
            "precision": p, "recall": r, "scored": True,
        }
    truth_dwell_count = sum(
        1 for ev in truth_events if ev.get("outcome") == "REACHED_SERVICE" and ev.get("dwell") is not None
    )
    return {
        "events": per_outcome,
        "dwellErrors": state.dwell_abs,
        "dwellSignedErrors": state.dwell_signed,
        "dwellMaeSeconds": round(statistics.mean(state.dwell_abs), 3) if state.dwell_abs else None,
        "dwellBiasSeconds": round(statistics.mean(state.dwell_signed), 3) if state.dwell_signed else None,
        "dwellMatched": len(state.dwell_abs),
        "truthDwellSamples": truth_dwell_count,
        "timestampAbsErrors": state.ts_abs,
        "timestampSignedErrors": state.ts_signed,
        "tillTimestampAbsErrors": state.till_ts_abs,
        "timestampMaeSeconds": round(statistics.mean(state.ts_abs), 3) if state.ts_abs else None,
        "timestampBiasSeconds": round(statistics.mean(state.ts_signed), 3) if state.ts_signed else None,
        "tillTimestampMaeSeconds": round(statistics.mean(state.till_ts_abs), 3) if state.till_ts_abs else None,
        "timestampMatched": len(state.ts_abs),
    }


# A headcount may inform an entry-time forecast only if it was observed at or before the entry, and is no older
# than this. One second matches the resolution the per-second queue-length comparison always used.
_ENTRY_READING_MAX_AGE_S = 1.0


def _latest_reading(readings: Sequence[tuple[float, int]], entry_s: float) -> int | None:
    """Headcount from the latest reading observed in [entry_s - max age, entry_s]; later readings are ignored."""
    index = bisect.bisect_right(readings, (entry_s, math.inf)) - 1
    if index < 0:
        return None
    seen_s, length = readings[index]
    return length if entry_s - seen_s <= _ENTRY_READING_MAX_AGE_S else None


def _wait_eval(
    truth_events: Sequence[dict[str, Any]],
    predict: Callable[[float], WaitEstimate],
    *,
    at_entry: bool,
) -> dict[str, Any]:
    abs_err: list[float] = []
    signed_err: list[float] = []
    excluded: Counter[str] = Counter()
    eligible = 0
    for ev in truth_events:
        true_dwell = ev.get("dwell")
        if ev.get("outcome") != "REACHED_SERVICE" or true_dwell is None:
            continue
        eligible += 1
        exit_s = float(ev["seconds"])
        raw_entry = ev.get("entrySeconds")
        query_s = (
            float(raw_entry) if raw_entry is not None else max(0.0, exit_s - float(true_dwell))
        ) if at_entry else exit_s
        wait = predict(query_s)
        if wait.wait_seconds is not None:
            diff = wait.wait_seconds - float(true_dwell)
            abs_err.append(abs(diff))
            signed_err.append(diff)
        else:
            excluded[wait.reason or "unavailable"] += 1
    return {
        "eligible": eligible,
        "samples": len(abs_err),
        "availability": round(len(abs_err) / eligible, 4) if eligible > 0 else None,
        "excluded": dict(excluded),
        "maeSeconds": round(statistics.mean(abs_err), 3) if abs_err else None,
        "biasSeconds": round(statistics.mean(signed_err), 3) if signed_err else None,
        "absErrors": abs_err,
        "signedErrors": signed_err,
    }


def _entry_wait_errors(
    truth_events: Sequence[dict[str, Any]], readings: Sequence[tuple[float, int]], history: WaitHistory
) -> dict[str, Any]:
    """Forecast wait at each completed entrant's entry timestamp and compare to their final observed dwell.

    ``readings`` are (observed seconds, headcount) in time order. Only a reading at or before the entry (and within
    the freshness limit) is used. The forecast filters both transition streams at the entry timestamp.
    """
    return _wait_eval(
        truth_events,
        lambda s: forecast_wait("live", _latest_reading(readings, s), s, history),
        at_entry=True,
    )


def _wait_errors(
    truth_events: Sequence[dict[str, Any]], second_lengths: dict[int, int], join_times: list[float]
) -> tuple[float | None, float | None, int]:
    """Retrospective Little's law error evaluated when an entrant exits at the till, from that second's headcount."""
    retro = _retrospective_wait(truth_events, second_lengths, join_times)
    return retro["maeSeconds"], retro["biasSeconds"], retro["samples"]


def _retrospective_wait(
    truth_events: Sequence[dict[str, Any]], second_lengths: dict[int, int], join_times: list[float]
) -> dict[str, Any]:
    return _wait_eval(
        truth_events, lambda s: estimate_wait("live", second_lengths.get(int(s)), s, join_times), at_entry=False,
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
    if reading.length is not None:
        state.readings.append((frame.media_seconds, reading.length))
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


def _annotated_outcomes(prov: dict[str, Any]) -> frozenset[str]:
    if prov.get("eventsAnnotated"):
        return frozenset(_OUTCOMES)
    if prov.get("tillAnnotated"):
        return frozenset({"REACHED_SERVICE"})
    return frozenset()


def _arrival_rate_stats(
    clip: dict[str, Any], pred_joins: list[float], truth_events: Sequence[dict[str, Any]], *, join_annotated: bool
) -> tuple[float, float | None, float | None]:
    span_s = max(float(clip.get("endSeconds", 0.0)) - float(clip.get("startSeconds", 0.0)), 1.0)
    pred_rate = round((len(pred_joins) / span_s) * 60.0, 2)
    if not join_annotated:
        return pred_rate, None, None
    truth_joins = sum(1 for ev in truth_events if ev.get("outcome") == "ENTERED_QUEUE")
    truth_rate = round((truth_joins / span_s) * 60.0, 2)
    return pred_rate, truth_rate, round(pred_rate - truth_rate, 2)


def _evaluate_combo(clip: dict[str, Any], cached: CachedPass, spec: ComboSpec) -> dict[str, Any]:
    tracker = tracker_for(spec.tracker_name, confidence=_DEFAULT_CONFIDENCE)
    engine = QueueEngine(_clip_rules(clip))
    acc = mm.MOTAccumulator(auto_id=True) if spec.mot_truth is not None else None
    by_second = {int(k): int(v) for k, v in clip["lengthsBySecond"].items()}
    state = _ComboAccum(spec, tracker, engine, by_second, set(), [], {}, [], [], [], acc)
    for frame, detected, d_ms in zip(cached.frames, cached.detections, cached.det_ms, strict=True):
        _step_combo_frame(frame, detected, d_ms, state)
    state.events.extend(engine.finish())
    return _build_clip_row(clip, cached, spec, state)


def _build_clip_row(
    clip: dict[str, Any], cached: CachedPass, spec: ComboSpec, state: _ComboAccum
) -> dict[str, Any]:
    prov = _clip_provenance(clip)
    truth_events = clip.get("events", [])
    matched = _match_events(state.events, truth_events, annotated_outcomes=_annotated_outcomes(prov))
    join_times = [e.seconds for e in state.events if e.outcome is Outcome.ENTERED_QUEUE]
    till_times = [e.seconds for e in state.events if e.outcome is Outcome.REACHED_SERVICE]
    origin = cached.frames[0].media_seconds if cached.frames else 0.0
    entry_wait = _entry_wait_errors(truth_events, state.readings, WaitHistory(join_times, till_times, origin))
    retro_wait = _retrospective_wait(truth_events, state.second_lengths, join_times)
    pred_rate, truth_rate, rate_err = _arrival_rate_stats(
        clip, join_times, truth_events, join_annotated=bool(prov.get("eventsAnnotated"))
    )
    dwell = observed_dwell(state.events)
    mot_row = (
        summarize_accumulator(
            state.acc, spec.tracker_name, sequence=clip["id"], detector=spec.detector_name,
            stride=spec.stride, frames=len(cached.frames),
        )
        if state.acc is not None
        else None
    )
    timing = latency_summary(state.step_ms)
    return {
        "scene": clip["id"], "split": clip["split"], "source": clip["source"], "provenance": prov,
        "detector": spec.detector_name, "tracker": spec.tracker_name, "stride": spec.stride,
        "experiment": f"{spec.detector_name} + {spec.tracker_name}",
        "frameSteps": len(state.step_ms), "stepMs": state.step_ms, "lengthErrors": state.length_errors,
        "lengthMae": round(statistics.mean(state.length_errors), 3) if state.length_errors else None,
        "usableSamples": len(state.length_errors), "sampledSeconds": len(state.by_second),
        "eventsScored": bool(prov.get("eventsAnnotated")), "tillScored": bool(prov.get("tillAnnotated")),
        "events": matched["events"],
        "truthEvents": {out: sum(1 for e in truth_events if e.get("outcome") == out) for out in _OUTCOMES},
        "dwellErrors": matched["dwellErrors"], "dwellSignedErrors": matched["dwellSignedErrors"],
        "dwellMaeSeconds": matched["dwellMaeSeconds"], "dwellBiasSeconds": matched["dwellBiasSeconds"],
        "dwellMatched": matched["dwellMatched"], "truthDwellSamples": matched["truthDwellSamples"],
        "observedDwell": {"samples": dwell.count, "p50Seconds": dwell.p50, "p90Seconds": dwell.p90},
        "timestampAbsErrors": matched["timestampAbsErrors"], "timestampSignedErrors": matched["timestampSignedErrors"],
        "tillTimestampAbsErrors": matched["tillTimestampAbsErrors"],
        "timestampMaeSeconds": matched["timestampMaeSeconds"], "timestampBiasSeconds": matched["timestampBiasSeconds"],
        "tillTimestampMaeSeconds": matched["tillTimestampMaeSeconds"], "timestampMatched": matched["timestampMatched"],
        "predArrivalRatePerMin": pred_rate, "truthArrivalRatePerMin": truth_rate, "arrivalRateErrorPerMin": rate_err,
        "entryWaitMaeSeconds": entry_wait["maeSeconds"], "entryWaitBiasSeconds": entry_wait["biasSeconds"],
        "entryWaitSamples": entry_wait["samples"], "entryWaitEligible": entry_wait["eligible"],
        "entryWaitAvailability": entry_wait["availability"],
        "entryWaitExcluded": entry_wait["excluded"],
        "entryWaitAbsErrors": entry_wait["absErrors"], "entryWaitSignedErrors": entry_wait["signedErrors"],
        "retrospectiveWaitMaeSeconds": retro_wait["maeSeconds"],
        "retrospectiveWaitBiasSeconds": retro_wait["biasSeconds"],
        "retrospectiveWaitSamples": retro_wait["samples"], "retroWaitEligible": retro_wait["eligible"],
        "retroWaitAbsErrors": retro_wait["absErrors"], "retroWaitSignedErrors": retro_wait["signedErrors"],
        "waitMaeSeconds": entry_wait["maeSeconds"], "waitBiasSeconds": entry_wait["biasSeconds"],
        "waitSamples": entry_wait["samples"],
        "idf1": mot_row["idf1"] if mot_row is not None else None,
        "gtDetections": mot_row["gtDetections"] if mot_row is not None else 0, "motAcc": state.acc,
        "p50Ms": timing[0] if timing else 0.0, "p95Ms": timing[1] if timing else 0.0,
    }


def _pool(part: Sequence[dict[str, Any]], key: str) -> list[float]:
    values: list[float] = []
    for row in part:
        values.extend(float(v) for v in row.get(key, ()))
    return values


def _pooled_idf1(part: Sequence[dict[str, Any]]) -> tuple[float | None, int]:
    accs = [(r["scene"], r["motAcc"]) for r in part if r.get("motAcc") is not None]
    total_gt = sum(int(r.get("gtDetections", 0)) for r in part if r.get("idf1") is not None)
    if accs:
        mh = mm.metrics.create()
        table = mh.compute_many(
            [acc for _, acc in accs],
            metrics=["idf1", "num_objects"],
            names=[name for name, _ in accs],
            generate_overall=True,
        )
        return round(float(table.loc["OVERALL", "idf1"]), 4), int(table.loc["OVERALL", "num_objects"])
    weighted = [(float(r["idf1"]), int(r.get("gtDetections", 1)) or 1) for r in part if r.get("idf1") is not None]
    if not weighted:
        return None, 0
    total_w = sum(w for _, w in weighted)
    return round(sum(val * w for val, w in weighted) / total_w, 4), total_gt


def _agg_outcome(part: Sequence[dict[str, Any]], outcome: str) -> tuple[float | None, float | None, dict[str, int]]:
    scored = [r["events"][outcome] for r in part if r["events"][outcome].get("scored", True)]
    if not scored:
        return None, None, {"tp": 0, "fp": 0, "fn": 0}
    tp = sum(e["tp"] for e in scored)
    fp = sum(e["fp"] for e in scored)
    fn = sum(e["fn"] for e in scored)
    p, rec = _precision_recall(tp, fp, fn)
    return p, rec, {"tp": tp, "fp": fp, "fn": fn}


def _mean_or_none(values: Sequence[float], *, digits: int = 3) -> float | None:
    return round(statistics.mean(values), digits) if values else None


def _wait_and_rate_summary(part: Sequence[dict[str, Any]]) -> dict[str, Any]:
    excluded: Counter[str] = Counter()
    for row in part:
        excluded.update(row.get("entryWaitExcluded", {}))
    entry_abs, entry_signed = _pool(part, "entryWaitAbsErrors"), _pool(part, "entryWaitSignedErrors")
    retro_abs, retro_signed = _pool(part, "retroWaitAbsErrors"), _pool(part, "retroWaitSignedErrors")
    entry_elig = sum(int(r.get("entryWaitEligible", 0)) for r in part)
    rate_errs = [float(r["arrivalRateErrorPerMin"]) for r in part if r.get("arrivalRateErrorPerMin") is not None]
    return {
        "arrivalRateMaePerMin": _mean_or_none([abs(e) for e in rate_errs], digits=2),
        "arrivalRateBiasPerMin": _mean_or_none(rate_errs, digits=2),
        "arrivalRateClips": len(rate_errs),
        "entryWaitMaeSeconds": _mean_or_none(entry_abs),
        "entryWaitBiasSeconds": _mean_or_none(entry_signed),
        "entryWaitSamples": len(entry_abs),
        "entryWaitEligible": entry_elig,
        "entryWaitExcluded": dict(excluded),
        "entryWaitAvailability": round(len(entry_abs) / entry_elig, 4) if entry_elig > 0 else None,
        "retrospectiveWaitMaeSeconds": _mean_or_none(retro_abs),
        "retrospectiveWaitBiasSeconds": _mean_or_none(retro_signed),
        "retrospectiveWaitSamples": len(retro_abs),
        "retrospectiveWaitEligible": sum(int(r.get("retroWaitEligible", 0)) for r in part),
        "waitMaeSeconds": _mean_or_none(entry_abs),
        "waitBiasSeconds": _mean_or_none(entry_signed),
    }


def _events_summary(part: Sequence[dict[str, Any]]) -> dict[str, Any]:
    join_p, join_r, join_counts = _agg_outcome(part, "ENTERED_QUEUE")
    leave_p, leave_r, leave_counts = _agg_outcome(part, "LEFT_UNSERVED")
    till_p, till_r, till_counts = _agg_outcome(part, "REACHED_SERVICE")
    return {
        "joinPrecision": join_p,
        "joinRecall": join_r,
        "joinCounts": join_counts,
        "leavePrecision": leave_p,
        "leaveRecall": leave_r,
        "leaveCounts": leave_counts,
        "tillPrecision": till_p,
        "tillRecall": till_r,
        "tillCounts": till_counts,
    }


def _aggregate_combo(rows: Sequence[dict[str, Any]], detector: str, tracker: str) -> dict[str, Any]:
    part = [r for r in rows if r["detector"] == detector and r["tracker"] == tracker]
    pooled_steps = _pool(part, "stepMs")
    timing = latency_summary(pooled_steps)
    p50_ms = round(timing[0], 2) if timing else round(statistics.mean([r["p50Ms"] for r in part]), 2) if part else 0.0
    p95_ms = round(timing[1], 2) if timing else round(max([r["p95Ms"] for r in part]), 2) if part else 0.0
    idf1, gt_detections = _pooled_idf1(part)
    return {
        "detector": detector, "tracker": tracker, "clipsEvaluated": len(part),
        "usableSeconds": sum(int(r["usableSamples"]) for r in part),
        "totalSeconds": sum(int(r["sampledSeconds"]) for r in part),
        "frameSteps": sum(int(r.get("frameSteps", 0)) for r in part) or len(pooled_steps),
        "lengthMae": _mean_or_none(_pool(part, "lengthErrors")),
        **_events_summary(part),
        "dwellMaeSeconds": _mean_or_none(_pool(part, "dwellErrors")),
        "dwellBiasSeconds": _mean_or_none(_pool(part, "dwellSignedErrors")),
        "dwellMatched": len(_pool(part, "dwellErrors")),
        "truthDwellSamples": sum(int(r.get("truthDwellSamples", 0)) for r in part),
        "timestampMaeSeconds": _mean_or_none(_pool(part, "timestampAbsErrors")),
        "timestampBiasSeconds": _mean_or_none(_pool(part, "timestampSignedErrors")),
        "tillTimestampMaeSeconds": _mean_or_none(_pool(part, "tillTimestampAbsErrors")),
        "timestampMatched": len(_pool(part, "timestampAbsErrors")),
        **_wait_and_rate_summary(part),
        "idf1": idf1, "motGtDetections": gt_detections, "p50Ms": p50_ms, "p95Ms": p95_ms,
    }


def _provenance_summary(rows: Sequence[dict[str, Any]], detectors: Sequence[str]) -> list[dict[str, Any]]:
    groups = (
        ("mot17_derived", "MOT17 (human boxes + QueueEngine-derived labels)", lambda r: r["source"] == "mot17"),
        ("wikimedia_draft", "Wikimedia (unchecked visual 1s drafts; no dwell truth)", lambda r: r["source"] != "mot17"),
    )
    summary: list[dict[str, Any]] = []
    for key, label, pred in groups:
        subset = [r for r in rows if pred(r)]
        if not subset:
            continue
        for det in detectors:
            for trk in _DEFAULT_TRACKERS:
                agg = _aggregate_combo(subset, det, trk)
                summary.append({"group": key, "label": label, **agg})
    return summary


def _public_clip_row(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k not in _PRIVATE_CLIP_KEYS}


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
    raw_rows: list[dict[str, Any]] = []
    for clip in [c for c in truth_data["clips"] if c["split"] == split]:
        video_path = workspace / "data" / clip["source"] / clip["file"]
        has_mot = clip["source"] == "mot17" and labels_zip.is_file()
        mot_truth = load_mot17_truth(labels_zip, clip["id"]) if has_mot else None
        for detector_name in detectors:
            cached = _run_detector_pass(clip, video_path, detector_name, settings, stride=stride)
            for tracker_name in _DEFAULT_TRACKERS:
                spec = ComboSpec(detector_name, tracker_name, mot_truth, stride)
                raw_rows.append(_evaluate_combo(clip, cached, spec))

    matrix = [_aggregate_combo(raw_rows, d, t) for d in detectors for t in _DEFAULT_TRACKERS]
    mot_ids = [c["id"] for c in truth_data["clips"] if c["split"] == split and c["source"] == "mot17"]
    wm_ids = [c["id"] for c in truth_data["clips"] if c["split"] == split and c["source"] != "mot17"]
    cmd = f"python -m queue_analytics.evaluation.real_benchmark --split {split} --stride {stride}"
    payload: dict[str, Any] = {
        "environment": describe(workspace, cmd),
        "truthHash": hashlib.sha256(truth_path.read_bytes()).hexdigest(),
        "split": split,
        "provenance": {
            "humanQueueReview": "pending",
            "humanTrajectories": mot_ids,
            "derivedQueueEvents": mot_ids,
            "uncheckedVisualDrafts": wm_ids,
        },
        "matrix": matrix,
        "provenanceBreakdown": _provenance_summary(raw_rows, detectors),
        "clips": [_public_clip_row(r) for r in raw_rows],
        "failureGallery": catalog_entries(settings.failures_dir),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "real-results.json").open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(payload, indent=2) + "\n")
    with (out_dir / "real-results.md").open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(render_real_markdown(payload))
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
