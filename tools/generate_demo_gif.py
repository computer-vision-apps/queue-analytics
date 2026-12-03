"""Generate an anonymized real-clip overlay GIF for README preview."""

from __future__ import annotations

import json
import struct
from collections.abc import Iterable
from pathlib import Path
from typing import Any, cast

import cv2
import numpy as np
from queue_analytics.domain.engine import QueueRules
from queue_analytics.domain.geometry import EntrySide, OrientedLine, Point
from queue_analytics.evaluation.failure_gallery import anonymize_frame_heads
from queue_analytics.settings import Settings
from queue_analytics.vision.decode import iter_frames, probe_video
from queue_analytics.vision.pipeline import (
    Pipeline,
    detection_confidence,
    detector_for,
    tracker_for,
)
from queue_analytics.vision.types import Image

_WIDTH = 640
_HEIGHT = 360
_MAX_GIF_BYTES = 5_000_000
_STEP_Q = 51.0
_BYTE_BLOCK = 255
_CLEAR_CODE = 256
_EOF_CODE = 257
_MAX_TABLE = 4096
_MAX_CODE_BITS = 12


def _cube_palette() -> bytes:
    levels = (0, 51, 102, 153, 204, 255)
    entries = bytearray(c for r in levels for g in levels for b in levels for c in (r, g, b))
    entries.extend(b"\x00\x00\x00" * (256 - 216))
    return bytes(entries)


def _quantize_bgr(frame: Image) -> bytes:
    resized = cv2.resize(frame, (_WIDTH, _HEIGHT), interpolation=cv2.INTER_AREA)
    b, g, r = cv2.split(resized)
    ri = np.rint(r.astype(np.float32) / _STEP_Q).astype(np.uint8)
    gi = np.rint(g.astype(np.float32) / _STEP_Q).astype(np.uint8)
    bi = np.rint(b.astype(np.float32) / _STEP_Q).astype(np.uint8)
    return (ri * 36 + gi * 6 + bi).tobytes()


class _BitPacker:
    def __init__(self) -> None:
        self.out = bytearray([8])
        self._sub = bytearray()
        self._acc = 0
        self._bits = 0

    def emit(self, code: int, size: int) -> None:
        self._acc |= code << self._bits
        self._bits += size
        while self._bits >= 8:
            self._sub.append(self._acc & 0xFF)
            self._acc >>= 8
            self._bits -= 8
            if len(self._sub) == _BYTE_BLOCK:
                self.out.append(_BYTE_BLOCK)
                self.out.extend(self._sub)
                self._sub.clear()

    def finish(self) -> bytes:
        if self._bits > 0:
            self._sub.append(self._acc & 0xFF)
        if self._sub:
            self.out.append(len(self._sub))
            self.out.extend(self._sub)
        self.out.append(0)
        return bytes(self.out)


def _lzw_encode(indices: bytes) -> bytes:
    packer = _BitPacker()
    table: dict[bytes, int] = {bytes([i]): i for i in range(_CLEAR_CODE)}
    next_code, code_bits = _EOF_CODE + 1, 9
    packer.emit(_CLEAR_CODE, code_bits)
    buf = b""
    for byte in indices:
        cand = buf + bytes((byte,))
        if cand in table:
            buf = cand
            continue
        packer.emit(table[buf], code_bits)
        if next_code < _MAX_TABLE:
            table[cand] = next_code
            next_code += 1
            if next_code - 1 == (1 << code_bits) and code_bits < _MAX_CODE_BITS:
                code_bits += 1
        else:
            packer.emit(_CLEAR_CODE, code_bits)
            table = {bytes([i]): i for i in range(_CLEAR_CODE)}
            next_code, code_bits = _EOF_CODE + 1, 9
        buf = bytes((byte,))
    if buf:
        packer.emit(table[buf], code_bits)
    packer.emit(_EOF_CODE, code_bits)
    return packer.finish()


def _write_gif89a(path: Path, frames: list[bytes], *, delay_cs: int = 22) -> None:
    buf = bytearray(b"GIF89a")
    buf.extend(struct.pack("<HHBBB", _WIDTH, _HEIGHT, 0xF7, 0, 0))
    buf.extend(_cube_palette())
    buf.extend(b"\x21\xFF\x0BNETSCAPE2.0\x03\x01\x00\x00\x00")
    for indexed in frames:
        buf.extend(b"\x21\xF9\x04\x04")
        buf.extend(struct.pack("<HB", delay_cs, 0))
        buf.extend((0x00, 0x2C))
        buf.extend(struct.pack("<HHHHB", 0, 0, _WIDTH, _HEIGHT, 0))
        buf.extend(_lzw_encode(indexed))
    buf.append(0x3B)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(buf))


def _hatch_box(image: Image, bounds: tuple[int, int, int, int], color: tuple[int, int, int]) -> None:
    x1, y1, x2, y2 = bounds
    span = (x2 - x1) + (y2 - y1)
    for offset in range(10, max(10, span), 16):
        p1 = (max(x1, x1 + offset - (y2 - y1)), min(y2, y1 + offset))
        p2 = (min(x2, x1 + offset), max(y1, y1 + offset - (x2 - x1)))
        cv2.line(image, p1, p2, color, 1)


def _draw_overlay(
    image: Image,
    clip: dict[str, Any],
    tracks: Iterable[Any],
    in_queue: frozenset[int],
    status: str,
    scale_x: float,
    scale_y: float,
) -> None:
    h, w = image.shape[:2]
    poly = [(round(x * (w - 1)), round(y * (h - 1))) for x, y in clip["polygon"]]
    for a, b in zip(poly, (*poly[1:], poly[0]), strict=True):
        cv2.line(image, a, b, (181, 235, 75), 2)
    ex = clip["exitLine"]
    cv2.line(
        image,
        (round(ex["a"][0] * (w - 1)), round(ex["a"][1] * (h - 1))),
        (round(ex["b"][0] * (w - 1)), round(ex["b"][1] * (h - 1))),
        (90, 210, 255),
        2,
    )
    for track in tracks:
        x1 = round(track.box.x1 * scale_x)
        y1 = round(track.box.y1 * scale_y)
        x2 = round(track.box.x2 * scale_x)
        y2 = round(track.box.y2 * scale_y)
        inside = track.track_id in in_queue
        color = (140, 240, 120) if inside else (80, 210, 255)
        cv2.rectangle(image, (x1, y1), (x2, y2), color, 2 if inside else 1)
        if inside:
            _hatch_box(image, (x1, y1, x2, y2), color)
        label = f"#{track.track_id} IN" if inside else f"#{track.track_id}"
        cv2.putText(image, label, (x1, max(38, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, 1, cv2.LINE_AA)
    cv2.rectangle(image, (0, 0), (w, 28), (16, 36, 40), -1)
    cv2.putText(image, status, (10, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (235, 250, 246), 1, cv2.LINE_AA)


def is_scene_cut(prev_small: Image | None, curr_small: Image, *, threshold: float = 30.0) -> bool:
    """Return True when consecutive downscaled frames jump across a shot boundary."""
    if prev_small is None:
        return False
    delta = np.abs(curr_small.astype(np.float32) - prev_small.astype(np.float32))
    return float(np.mean(delta)) > threshold


def generate_gif(out_gif: Path, preview_png: Path | None = None) -> int:
    root = Path.cwd()
    settings = Settings.from_env(root=root)
    truth = json.loads((root / "evaluation" / "real_truth.json").read_text(encoding="utf-8"))
    clip = next(c for c in truth["clips"] if c["id"] == "flying_tiger_queue")
    video = root / "data" / clip["source"] / clip["file"]
    ex = clip["exitLine"]
    rules = QueueRules(
        tuple(Point(x, y) for x, y in clip["polygon"]),
        OrientedLine(Point(*ex["a"]), Point(*ex["b"]), EntrySide(ex["serviceSide"])),
    )
    pipe = Pipeline(
        detector_for("yolox", settings.model_path, detection_confidence(0.30, tracker_name="bytetrack")),
        rules,
        confidence=0.30,
        tracker=tracker_for("bytetrack", confidence=0.30),
    )
    anon_det = detector_for("yolox", settings.model_path, 0.12)
    info = probe_video(video, settings.video_limits)
    sx, sy = _WIDTH / info.width, _HEIGHT / info.height

    joins, tills, gif_frames = 0, 0, []
    prev_small: Image | None = None
    for step, frame in enumerate(iter_frames(video, settings.video_limits, start=int(20.92 * info.fps), stride=3)):
        if frame.media_seconds > 25.16 or len(gif_frames) >= 24:
            break
        raw_small = cast(Image, cv2.resize(frame.image, (_WIDTH, _HEIGHT), interpolation=cv2.INTER_AREA))
        if is_scene_cut(prev_small, raw_small):
            break
        prev_small = raw_small
        result = pipe.accept(frame)
        joins += sum(ev.outcome.value == "ENTERED_QUEUE" for ev in result.reading.events)
        tills += sum(ev.outcome.value == "REACHED_SERVICE" for ev in result.reading.events)
        if step % 2 == 0:
            canvas = cast(Image, frame.image.copy())
            anon = [d.box for d in anon_det.detect(frame).detections]
            anonymize_frame_heads(canvas, [*[t.box for t in result.tracks], *anon], extra_bands=((0.0, 0.34, 1.0, 0.55),))
            small = cast(Image, cv2.resize(canvas, (_WIDTH, _HEIGHT), interpolation=cv2.INTER_AREA))
            q_len = result.reading.length if result.reading.length is not None else "-"
            status = f"flying_tiger_queue | YOLOX+ByteTrack | Queue:{q_len} Join:{joins} Till:{tills}"
            _draw_overlay(small, clip, result.tracks, result.in_queue, status, sx, sy)
            gif_frames.append(_quantize_bgr(small))
            if preview_png is not None and len(gif_frames) == 10:
                cv2.imwrite(str(preview_png), small)

    _write_gif89a(out_gif, gif_frames, delay_cs=22)
    size = out_gif.stat().st_size
    if size > _MAX_GIF_BYTES:
        raise ValueError(f"GIF exceeds 5 MB limit: {size}")
    return size


if __name__ == "__main__":
    out = Path("docs/screenshots/demo-overlay.gif")
    sample = Path(".tmp/gif-check-frame.png")
    sample.parent.mkdir(parents=True, exist_ok=True)
    bytes_written = generate_gif(out, preview_png=sample)
    print(f"wrote {out} ({bytes_written} bytes)")
