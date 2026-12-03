"""Generate blind annotation templates with zero counter predictions, track IDs, or draft counts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from queue_analytics.catalog import ClipEntry
from queue_analytics.service.config import QueueConfig


def build_blind_template(
    truth_data: dict[str, Any],
    *,
    split: str | None = None,
    clip_id: str | None = None,
) -> dict[str, Any]:
    """Return a blind annotation JSON pack stripping predictions, track IDs, and prior draft counts."""
    clips: list[dict[str, Any]] = []
    for clip in truth_data.get("clips", []):
        if split is not None and clip.get("split") != split:
            continue
        if clip_id is not None and clip.get("id") != clip_id:
            continue
        seconds = sorted(int(k) for k in clip.get("lengthsBySecond", {}))
        clips.append(
            {
                "id": clip["id"],
                "source": clip["source"],
                "file": clip["file"],
                "sha256": clip.get("sha256", ""),
                "split": clip["split"],
                "startSeconds": clip.get("startSeconds", 0.0),
                "endSeconds": clip.get("endSeconds"),
                "polygon": clip["polygon"],
                "exitLine": clip["exitLine"],
                "annotator": "",
                "reviewNotes": "",
                "eventsAnnotated": None,
                "dwellAnnotated": None,
                "lengthsBySecond": {str(sec): None for sec in seconds},
                "events": [],
            }
        )
    return {
        "schemaVersion": 1,
        "purpose": "Blind human annotation template (predictions, track IDs, and prior draft marks excluded).",
        "humanReviewStatus": "pending",
        "clips": clips,
    }


def build_run_blind_template(clip: ClipEntry, config: QueueConfig) -> dict[str, Any]:
    """Return a blind annotation JSON pack for one configured clip without any run predictions."""
    total_seconds = max(int(clip.duration_seconds), 1)
    return {
        "schemaVersion": 1,
        "purpose": "Blind human annotation template (predictions, track IDs, and prior draft marks excluded).",
        "humanReviewStatus": "pending",
        "clips": [
            {
                "id": clip.sample_id,
                "source": "catalog",
                "file": clip.video_path.name,
                "sha256": clip.sha256,
                "split": clip.split,
                "startSeconds": 0.0,
                "endSeconds": round(clip.duration_seconds, 3),
                "polygon": [[p.x, p.y] for p in config.roiPolygon],
                "exitLine": {
                    "a": [config.exitLine.a.x, config.exitLine.a.y],
                    "b": [config.exitLine.b.x, config.exitLine.b.y],
                    "serviceSide": config.exitLine.serviceSide,
                },
                "annotator": "",
                "reviewNotes": "",
                "eventsAnnotated": None,
                "dwellAnnotated": None,
                "lengthsBySecond": {str(sec): None for sec in range(total_seconds)},
                "events": [],
            }
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--truth", type=Path, default=Path("evaluation/real_truth.json"))
    parser.add_argument("--split", choices=("train", "test"))
    parser.add_argument("--clip")
    parser.add_argument("--out", type=Path, default=Path(".tmp/blind-annotation-template.json"))
    args = parser.parse_args(argv)
    truth_data = json.loads(args.truth.read_text(encoding="utf-8"))
    template = build_blind_template(truth_data, split=args.split, clip_id=args.clip)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(template, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
