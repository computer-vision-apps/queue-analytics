"""Reproducible comparisons on registered checkout scenes."""

import argparse
import hashlib
import json
import math
import statistics
import time
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from queue_analytics.catalog import Catalog, ClipEntry
from queue_analytics.domain.engine import QueueRules, Transition
from queue_analytics.domain.geometry import Point
from queue_analytics.domain.summary import dwell_samples, observed_dwell
from queue_analytics.evaluation.environment import describe
from queue_analytics.evaluation.quality import Quality, visible_boxes
from queue_analytics.settings import Settings
from queue_analytics.synthetic.scenes import DEFAULT_RULES, SceneSpec, scenes
from queue_analytics.synthetic.truth import Label, labels
from queue_analytics.vision.decode import iter_frames
from queue_analytics.vision.pipeline import Pipeline, detection_confidence, detector_for, latency_summary, tracker_for

_MATCH_WINDOW_SECONDS = 1.5
_STATIONARY_START = 8
_STATIONARY_END = 39


def _outcomes(events: list[Transition], expected: list[Label], fps: int) -> dict[str, object]:
    remaining = set(range(len(expected)))
    counts: Counter[str] = Counter()
    dwell = []
    for event in events:
        options = sorted((abs(expected[i].frame / fps - event.seconds), i) for i in remaining)
        viable = [
            (delta, i)
            for delta, i in options
            if delta <= _MATCH_WINDOW_SECONDS and expected[i].outcome == event.outcome
        ]
        if not viable:
            counts[f"extra.{event.outcome}"] += 1
            continue
        _, i = viable[0]
        remaining.remove(i)
        counts[f"matched.{event.outcome}"] += 1
        true_dwell = expected[i].dwell
        if true_dwell is not None and event.dwell is not None:
            dwell.append(abs(true_dwell - event.dwell))
    counts.update(f"missed.{expected[i].outcome}" for i in remaining)
    waiting = dwell_samples(dwell)
    return {
        "outcomes": dict(counts),
        "dwellMatched": waiting.count,
        "dwellAbsoluteErrors": dwell,
        "dwellErrorP50": waiting.p50,
        "dwellErrorP90": waiting.p90,
    }


@dataclass(frozen=True)
class Variant:
    detector: str
    label: str
    confidence: float = 0.30
    rules: QueueRules = DEFAULT_RULES
    stride: int = 1
    nms_iou: float = 0.45
    tracker: str = "greedy"


def variants(include_yolox: bool) -> tuple[Variant, ...]:
    shifted = tuple(Point(p.x + 0.03, p.y) for p in DEFAULT_RULES.polygon)
    shrunk = tuple(Point(0.52 + (p.x - 0.52) * 0.90, 0.725 + (p.y - 0.725) * 0.90) for p in DEFAULT_RULES.polygon)
    extra = (
        Variant("frozen", "raw membership", rules=replace(DEFAULT_RULES, band=0, stable_frames=1)),
        Variant("frozen", "ROI shifted 3%", rules=replace(DEFAULT_RULES, polygon=shifted)),
        Variant("frozen", "ROI shrunk 10%", rules=replace(DEFAULT_RULES, polygon=shrunk)),
        Variant("frozen", "score at least .75", confidence=0.75),
    )
    return (
        (*extra, Variant("frozen", "frozen stride 4", stride=4), Variant("yolox", "YOLOX stride 4", stride=4))
        if include_yolox
        else extra
    )


def measure(scene: SceneSpec, clip: ClipEntry, variant: Variant, settings: Settings) -> dict[str, object]:
    detect_score = detection_confidence(variant.confidence, variant.tracker)
    engine = Pipeline(
        detector_for(variant.detector, settings.model_path, detect_score, nms_iou=variant.nms_iou),
        variant.rules,
        confidence=variant.confidence,
        tracker=tracker_for(variant.tracker, confidence=variant.confidence),
    )
    quality = Quality()
    expected, lengths = labels(scene)
    errors = []
    stationary = []
    latencies = []
    sample_step = math.lcm(scene.fps, variant.stride)
    observations: dict[int, dict[str, int | str | None]] = {
        index: {"seconds": index // scene.fps, "expected": lengths[index],
                "estimated": None, "unavailableReason": "not_decoded"}
        for index in range(0, scene.frames, sample_step)
    }
    events: list[Transition] = []
    for frame in iter_frames(clip.video_path, settings.video_limits, stride=variant.stride):
        start = time.perf_counter()
        result = engine.accept(frame)
        latencies.append(1_000 * (time.perf_counter() - start))
        events.extend(result.reading.events)
        if result.detected.usable:
            quality.accept(
                visible_boxes(scene, frame.index),
                [d.box for d in result.detected.detections if d.confidence >= variant.confidence],
                {track.track_id: track.box for track in result.tracks},
            )
        if frame.index in observations:
            observations[frame.index].update(estimated=result.reading.length, unavailableReason=result.detected.reason)
            if result.reading.length is not None:
                errors.append(abs(result.reading.length - lengths[frame.index]))
        if (
            scene.scene_id == "stationary"
            and frame.index % scene.fps == 0
            and _STATIONARY_START <= frame.media_seconds < _STATIONARY_END
        ):
            stationary.append(
                {
                    "seconds": frame.media_seconds,
                    "expected": lengths[frame.index],
                    "detectedBoxes": len(result.detected.detections),
                    "estimated": result.reading.length,
                }
            )
    events.extend(engine.engine.finish())
    dwell = observed_dwell(events)
    timing = latency_summary(latencies)
    return {
        "scene": scene.scene_id,
        "split": scene.split,
        "conditions": scene.conditions,
        "detector": variant.detector,
        "experiment": variant.label,
        "clipHash": clip.sha256,
        "expectedEvents": dict(Counter(event.outcome for event in expected)),
        "countedEvents": dict(Counter(event.outcome for event in events)),
        "lengthMae": round(statistics.mean(errors), 4) if errors else None,
        "usableSamples": len(errors),
        "sampledSeconds": len(observations),
        "observations": list(observations.values()),
        "observedDwell": {"samples": dwell.count, "p50Seconds": dwell.p50, "p90Seconds": dwell.p90},
        "p50Ms": timing[0] if timing else 0.0,
        "p95Ms": timing[1] if timing else 0.0,
        "stationary": stationary,
        **quality.metrics(),
        **_outcomes(events, expected, scene.fps),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("evaluation/results"))
    parser.add_argument("--only")
    parser.add_argument(
        "--detectors",
        nargs="+",
        choices=("motion", "reference", "frozen", "exposure_frozen", "yolox"),
        default=["motion", "reference", "frozen"],
    )
    parser.add_argument("--sweeps", action="store_true")
    parser.add_argument("--yolox", action="store_true")
    args = parser.parse_args()
    root = Path.cwd()
    settings = Settings.from_env(root=root)
    catalog = Catalog.load(settings.samples_dir)
    rows = []
    for scene in scenes():
        if args.only and scene.scene_id != args.only:
            continue
        clip = catalog.get(scene.scene_id)
        catalog.verify(clip)
        options = tuple(Variant(detector, detector) for detector in args.detectors)
        if args.sweeps:
            options += variants(args.yolox)
        for variant in options:
            rows.append(measure(scene, clip, variant, settings))
    if not rows:
        parser.error("no matching scenes")
    args.out.mkdir(parents=True, exist_ok=True)
    manifest_hash = hashlib.sha256((settings.samples_dir / "manifest.json").read_bytes()).hexdigest()
    output = {
        "environment": describe(root, "python -m queue_analytics.evaluation.experiments"),
        "manifestHash": manifest_hash,
        "scenes": rows,
        "noSealedRun": True,
    }
    (args.out / "results.json").write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
