"""Generate faceless local clips and a versioned, hash-verified manifest.

`manifest.json` is tracked analysis evidence and is rewritten only when that evidence changes. Browser (VP8)
copies are not byte-reproducible, so their hashes go to the generated `playback.json` beside it.
"""

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import cv2

from queue_analytics.synthetic.render import SceneRenderer
from queue_analytics.synthetic.scenes import SceneSpec, scenes
from queue_analytics.synthetic.truth import truth


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _render(scene: SceneSpec, path: Path, codec: str) -> str:
    renderer = SceneRenderer(scene)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*codec), scene.fps, (scene.width, scene.height))
    try:
        if not writer.isOpened():
            raise RuntimeError(f"Video writer unavailable for {path.suffix}")
        for index in range(scene.frames):
            writer.write(renderer.frame(index))
    finally:
        writer.release()
    return _digest(path)


def _entry(scene: SceneSpec, output: Path) -> dict[str, Any]:
    video = output / f"{scene.scene_id}.mp4"
    annotation = output / f"{scene.scene_id}.truth.json"
    digest = _render(scene, video, "mp4v")
    data = truth(scene)
    annotation.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    return {
        "id": scene.scene_id,
        "title": scene.scene_id,
        "file": video.name,
        "truth": annotation.name,
        "sha256": digest,
        "width": scene.width,
        "height": scene.height,
        "fps": scene.fps,
        "frames": scene.frames,
        "seed": scene.seed,
        "conditions": list(scene.conditions),
        "split": scene.split,
        "license": "authored synthetic, local evaluation",
        "annotation": "generated-from-script v1",
        "subjects": "faceless drawn actors",
        "expectedIn": 0,
        "expectedOut": 0,
    }


def _read(path: Path) -> dict[str, Any]:
    """A previously generated JSON document, or an empty one when absent or unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _analysis(entry: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in entry.items() if key != "playback"}


def _browser_copy(
    scene: SceneSpec, output: Path, source: str, *, record: dict[str, Any], previous: dict[str, Any]
) -> dict[str, str]:
    """Keep a copy that still matches a recorded hash for this footage; encode only when none does."""
    path = output / f"{scene.scene_id}.webm"
    known = set()
    if record.get("sourceSha256") == source:
        known.add(record.get("sha256"))
    if previous.get("sha256") == source:
        known.add(previous.get("playback", {}).get("sha256"))
    digest = _digest(path) if path.is_file() else None
    if digest is None or digest not in known:
        digest = _render(scene, path, "VP80")
    return {"file": path.name, "sha256": digest, "sourceSha256": source}


def _write_manifest(path: Path, entries: list[dict[str, Any]], previous: dict[str, dict[str, Any]]) -> None:
    """Leave the tracked file byte for byte alone unless the analysis evidence itself changed."""
    if [_analysis(entry) for entry in previous.values()] == entries:
        return
    for entry in entries:
        old = previous.get(entry["id"], {})
        if "playback" in old and _analysis(old) == entry:
            entry["playback"] = old["playback"]
    _write(path, {"schemaVersion": 1, "clips": entries})


def generate(output: Path, suite: tuple[SceneSpec, ...], *, playback: bool = False) -> None:
    output.mkdir(parents=True, exist_ok=True)
    manifest, sidecar = output / "manifest.json", output / "playback.json"
    previous = {entry["id"]: entry for entry in _read(manifest).get("clips", [])}
    records = _read(sidecar).get("clips", {})
    entries = [_entry(scene, output) for scene in suite]
    if playback:
        copies = {
            scene.scene_id: _browser_copy(
                scene,
                output,
                entry["sha256"],
                record=records.get(scene.scene_id, {}),
                previous=previous.get(scene.scene_id, {}),
            )
            for scene, entry in zip(suite, entries, strict=True)
        }
        if copies != records:
            _write(sidecar, {"schemaVersion": 1, "clips": copies})
    _write_manifest(manifest, entries, previous)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    generate(args.output, scenes(), playback=True)


if __name__ == "__main__":
    main()
