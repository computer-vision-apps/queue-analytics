"""Download the pinned YOLOX-s ONNX weights into models/ and verify their SHA-256 before keeping them.

This is the only network access the project performs, it is explicit, and it is never run implicitly.
Usage: python tools/fetch_model.py
"""

import sys
import urllib.request
from pathlib import Path

from queue_analytics.vision.yolox import (
    MODEL_SHA256,
    MODEL_URL,
    ModelError,
    verify_model,
)

MAX_BYTES = 60_000_000


def main() -> int:
    target = (
        Path(__file__).resolve().parents[1]
        / "models"
        / "object_detection_yolox_2022nov.onnx"
    )
    target.parent.mkdir(exist_ok=True)
    partial = target.with_suffix(".part")
    if not MODEL_URL.startswith("https://huggingface.co/"):
        sys.stderr.write("refusing a model URL outside the pinned host\n")
        return 2
    sys.stdout.write(f"downloading {MODEL_URL}\n")
    received = 0
    with (
        urllib.request.urlopen(MODEL_URL, timeout=60) as response,
        partial.open("wb") as out,
    ):
        while chunk := response.read(1 << 20):
            received += len(chunk)
            if received > MAX_BYTES:
                partial.unlink(missing_ok=True)
                sys.stderr.write("download exceeded the size bound; discarded\n")
                return 2
            out.write(chunk)
    try:
        verify_model(partial)
    except ModelError as error:
        partial.unlink(missing_ok=True)
        sys.stderr.write(f"verification failed, file discarded: {error}\n")
        return 1
    partial.replace(target)
    sys.stdout.write(f"ok: {target} sha256={MODEL_SHA256}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
