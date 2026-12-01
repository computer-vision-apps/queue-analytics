#!/usr/bin/env python3
"""Download and verify openly licensed real-world queue clips from Wikimedia Commons.

Usage:
    python tools/fetch_clips.py           # download missing clips and verify SHA-256
    python tools/fetch_clips.py --verify  # verify existing files without downloading

All clips live under ``data/real_clips/`` (gitignored) and are never committed.
See ``docs/dataset-register.md`` for full license and attribution records.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

import cv2

_USER_AGENT = "QueueAnalyticsEval/0.2 (https://github.com/computer-vision-apps/queue-analytics; research)"
_MAX_CLIP_BYTES = 120_000_000

CLIPS: tuple[dict[str, str], ...] = (
    {
        "id": "guatire_store_line",
        "url": (
            "https://upload.wikimedia.org/wikipedia/commons/transcoded/a/af/"
            "Waiting_line_to_buy_toilet_paper%2C_in_Guatire%2C_Venezuela.ogv/"
            "Waiting_line_to_buy_toilet_paper%2C_in_Guatire%2C_Venezuela.ogv.480p.vp9.webm"
        ),
        "sha256": "66a1ca33016afec42929908472a07921c170abce73fd2f41204ffa6e8298e91e",
        "license": "CC0",
        "source": "https://commons.wikimedia.org/wiki/File:Waiting_line_to_buy_toilet_paper,_in_Guatire,_Venezuela.ogv",
        "split": "train",
    },
    {
        "id": "caracas_bank_queue",
        "url": "https://upload.wikimedia.org/wikipedia/commons/1/14/Venezuelans_queuing_at_banks_in_Caracas.webm",
        "sha256": "a07e642c6da8d1532fe5f4c127fe5af0947e407974d28fcb19f4446378376441",
        "license": "Public domain (VOA)",
        "source": "https://commons.wikimedia.org/wiki/File:Venezuelans_queuing_at_banks_in_Caracas.webm",
        "split": "train",
    },
    {
        "id": "nawaka_food_line",
        "url": (
            "https://upload.wikimedia.org/wikipedia/commons/4/45/"
            "NaWaKa_2018_-_food_distubution_center_waiting_line.webm"
        ),
        "sha256": "0d88e7ac50406acb5c215f9addfbb86d6f767b970b5089a75edb6e4141c4cd44",
        "license": "CC0",
        "source": "https://commons.wikimedia.org/wiki/File:NaWaKa_2018_-_food_distubution_center_waiting_line.webm",
        "split": "train",
    },
    {
        "id": "flying_tiger_queue",
        "url": (
            "https://upload.wikimedia.org/wikipedia/commons/4/48/"
            "Jubileum_Flying_Tiger_zorgt_voor_enorme_drukte_Burchtstraat.webm"
        ),
        "sha256": "4db0393601335641ea601edc1c72b2654e7cdbdb25d240b30726f3a39a818a0f",
        "license": "CC BY 3.0",
        "source": "https://commons.wikimedia.org/wiki/File:Jubileum_Flying_Tiger_zorgt_voor_enorme_drukte_Burchtstraat.webm",
        "split": "test",
    },
    {
        "id": "tarragona_queue",
        "url": "https://upload.wikimedia.org/wikipedia/commons/b/b6/Voters_queue_in_Campclar%2C_Tarragona.webm",
        "sha256": "c383afea712c5470b4326ffa8c64821a702d99b3e9e3a8095f26774c633309c5",
        "license": "CC BY-SA 4.0",
        "source": "https://commons.wikimedia.org/wiki/File:Voters_queue_in_Campclar,_Tarragona.webm",
        "split": "test",
    },
    {
        "id": "minsk_queue_1",
        "url": (
            "https://upload.wikimedia.org/wikipedia/commons/transcoded/2/2b/"
            "Queue_1_-_Belarus%2C_Minsk%2C_Presidential_Voting_2020.webm/"
            "Queue_1_-_Belarus%2C_Minsk%2C_Presidential_Voting_2020.webm.480p.vp9.webm"
        ),
        "sha256": "ef51658e7bc3435d5017c9ed6acf8627b1066db9d6483b2a47e28f618a17f755",
        "license": "CC BY-SA 4.0",
        "source": "https://commons.wikimedia.org/wiki/File:Queue_1_-_Belarus,_Minsk,_Presidential_Voting_2020.webm",
        "split": "test",
    },
)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, dest: Path) -> None:
    if not url.startswith("https://upload.wikimedia.org/"):
        raise ValueError(f"refusing unpinned host: {url}")
    partial = dest.with_suffix(".part")
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    received = 0
    try:
        with urllib.request.urlopen(req, timeout=180) as response, partial.open("wb") as out:
            while chunk := response.read(1 << 20):
                received += len(chunk)
                if received > _MAX_CLIP_BYTES:
                    raise ValueError("download exceeded size bound")
                out.write(chunk)
        partial.replace(dest)
    except Exception:
        partial.unlink(missing_ok=True)
        raise


def write_manifest(out: Path) -> int:
    """Write a Catalog manifest.json for all verified licensed clips present under `out`."""
    entries: list[dict[str, object]] = []
    manifest = out / "manifest.json"
    for clip in CLIPS:
        dest = out / f"{clip['id']}.webm"
        if not dest.is_file() or file_sha256(dest) != clip["sha256"]:
            continue
        cap = cv2.VideoCapture(str(dest))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
        frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1)
        cap.release()
        if width <= 0 or height <= 0:
            continue
        entries.append(
            {
                "id": clip["id"],
                "title": f"{clip['id']} ({clip['license']})",
                "file": dest.name,
                "truth": "manifest.json",
                "sha256": clip["sha256"],
                "width": width,
                "height": height,
                "fps": round(fps, 3),
                "frames": max(frames, 1),
                "conditions": ["real-world", clip["split"]],
                "split": clip["split"],
                "license": clip["license"],
                "annotation": "Wikimedia Commons",
                "subjects": "Public queue footage",
                "expectedIn": 0,
                "expectedOut": 0,
            }
        )
    manifest.write_text(json.dumps({"clips": entries}, indent=2) + "\n", encoding="utf-8")
    return len(entries)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download and verify real queue clips.")
    parser.add_argument("--verify", action="store_true", help="check existing hashes only, do not download")
    parser.add_argument("--manifest", action="store_true", help="write manifest.json for verified local clips")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data" / "real_clips",
        help="target directory for downloaded clips",
    )
    args = parser.parse_args(argv)
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)

    errors = 0
    for clip in CLIPS:
        dest = out / f"{clip['id']}.webm"
        expected = clip["sha256"]
        if dest.is_file():
            actual = file_sha256(dest)
            if actual == expected:
                print(f"[OK  ] {clip['id']} ({clip['split']}, {clip['license']})")
                continue
            if args.verify:
                print(f"[FAIL] {clip['id']}: hash mismatch (expected {expected[:12]}, got {actual[:12]})")
                errors += 1
                continue
        elif args.verify:
            print(f"[MISS] {clip['id']}: file not present at {dest}")
            errors += 1
            continue

        print(f"[GET ] {clip['id']} from {clip['url']}")
        try:
            _download(clip["url"], dest)
            actual = file_sha256(dest)
            if actual != expected:
                dest.unlink(missing_ok=True)
                print(f"[FAIL] {clip['id']}: SHA-256 mismatch after download")
                errors += 1
            else:
                print(f"[OK  ] {clip['id']}: verified")
        except (OSError, ValueError) as exc:
            print(f"[ERR ] {clip['id']}: {exc}")
            errors += 1
    if args.manifest:
        count = write_manifest(out)
        print(f"[INFO] wrote manifest with {count} verified clip(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
