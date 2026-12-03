#!/usr/bin/env python3
"""Download and verify MOT17 static-camera sequences and labels for tracker benchmarking.

MOT17 is published under Creative Commons Attribution-NonCommercial-ShareAlike 3.0
(CC BY-NC-SA 3.0): research and non-commercial use with attribution, no redistribution
in modified repositories without preserving the same license.
Source: https://motchallenge.net/data/MOT17/

Usage:
    python tools/fetch_mot17.py           # download missing files and verify SHA-256
    python tools/fetch_mot17.py --verify  # check existing SHA-256 hashes only
"""

from __future__ import annotations

import argparse
import hashlib
import urllib.request
from pathlib import Path

_USER_AGENT = "QueueAnalyticsEval/0.2 (https://github.com/computer-vision-apps/queue-analytics; research)"
_MAX_BYTES = 100_000_000

ARTIFACTS: tuple[dict[str, str], ...] = (
    {
        "id": "MOT17Labels.zip",
        "url": "https://motchallenge.net/data/MOT17Labels.zip",
        "sha256": "0aa79322e91583369f42f17c4d79a0b145380d8732487bba59272048dc82b2b9",
        "role": "ground truth annotations and sequence metadata (train split)",
    },
    {
        "id": "MOT17-02-FRCNN-raw.mp4",
        "url": "https://motchallenge.net/sequenceVideos/MOT17-02-FRCNN-raw.mp4",
        "sha256": "d560bc50e1942d5c7335c937c8ac513aa87bb41ea51ae21fa02f661151d5a066",
        "role": "static square camera, moderate density (test)",
    },
    {
        "id": "MOT17-04-FRCNN-raw.mp4",
        "url": "https://motchallenge.net/sequenceVideos/MOT17-04-FRCNN-raw.mp4",
        "sha256": "ab0d2fc03bce5e112abe9a173de7a2d70b39875c0af3eca49d6160c6e317e495",
        "role": "elevated static shopping street, dense crowd (test)",
    },
    {
        "id": "MOT17-09-FRCNN-raw.mp4",
        "url": "https://motchallenge.net/sequenceVideos/MOT17-09-FRCNN-raw.mp4",
        "sha256": "44472faa5643b173fa9b0d4837d3018cd1f5c4a3f13ab4bc9f865cf552022f9d",
        "role": "static storefront entrance, moderate crowd (train)",
    },
)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, dest: Path) -> None:
    if not url.startswith("https://motchallenge.net/"):
        raise ValueError(f"refusing unpinned host: {url}")
    partial = dest.with_suffix(".part")
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    received = 0
    try:
        with urllib.request.urlopen(req, timeout=180) as response, partial.open("wb") as out:
            while chunk := response.read(1 << 20):
                received += len(chunk)
                if received > _MAX_BYTES:
                    raise ValueError("download exceeded size bound")
                out.write(chunk)
        partial.replace(dest)
    except Exception:
        partial.unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download and verify MOT17 benchmark files.")
    parser.add_argument("--verify", action="store_true", help="check existing hashes only, do not download")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data" / "mot17",
        help="target directory for MOT17 files",
    )
    args = parser.parse_args(argv)
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)

    errors = 0
    for item in ARTIFACTS:
        dest = out / item["id"]
        expected = item["sha256"]
        if dest.is_file():
            actual = file_sha256(dest)
            if actual == expected:
                print(f"[OK  ] {item['id']} ({item['role']})")
                continue
            if args.verify:
                print(f"[FAIL] {item['id']}: hash mismatch (expected {expected[:12]}, got {actual[:12]})")
                errors += 1
                continue
        elif args.verify:
            print(f"[MISS] {item['id']}: not found at {dest}")
            errors += 1
            continue

        print(f"[GET ] {item['id']} from {item['url']}")
        try:
            _download(item["url"], dest)
            actual = file_sha256(dest)
            if actual != expected:
                dest.unlink(missing_ok=True)
                print(f"[FAIL] {item['id']}: hash mismatch after download")
                errors += 1
            else:
                print(f"[OK  ] {item['id']}: verified")
        except (OSError, ValueError) as exc:
            print(f"[ERR ] {item['id']}: {exc}")
            errors += 1
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
