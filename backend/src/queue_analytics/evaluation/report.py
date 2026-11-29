"""Generate readable benchmark tables from measured JSON."""

import argparse
import json
from pathlib import Path
from typing import Any


def number(value: float | None) -> str:
    return "—" if value is None else f"{value:.3f}"


def rows_by_split(rows: list[dict[str, Any]]) -> list[str]:
    lines = []
    for split in ("tuning", "development", "held-out", "sealed"):
        part = [row for row in rows if row["split"] == split]
        if not part:
            continue
        lines.extend(
            [
                f"## {split.capitalize()}",
                "",
                "| Scene | Variant | Queue MAE | Usable / sampled | Precision | Recall | "
            "ID switches / fragments | p95 ms |",
                "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in part:
            lines.append(
                f"| {row['scene']} | {row.get('experiment', row['detector'])} | {number(row['lengthMae'])} | "
                f"{row['usableSamples']}/{row['sampledSeconds']} | {number(row.get('precisionAtIou30'))} | "
                f"{number(row.get('recallAtIou30'))} | {row.get('idSwitches', '—')} / "
                f"{row.get('trackFragments', '—')} | {number(row['p95Ms'])} |"
            )
        lines.append("")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8"))
    env = data["environment"]
    lines = [
        "# Queue Analytics measured evaluation",
        "",
        f"CPU: {env['cpu']} ({env['logicalCores']} logical cores). Python {env['python']}, OpenCV {env['opencv']}.",
        f"Measurement UTC: {env['date']}. No GPU used.",
        "",
        "Length MAE uses usable one-second points. Detection uses approximate scripted boxes at IoU 0.30.",
        "Processing time covers detection, tracking and queue decisions. It excludes decode, display and SQL.",
        "",
        *rows_by_split(data["scenes"]),
    ]
    args.output.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
