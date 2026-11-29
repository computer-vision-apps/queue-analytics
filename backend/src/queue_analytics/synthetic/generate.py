"""Generate faceless local clips and a versioned, hash-verified manifest."""

import argparse
import hashlib
import json
from pathlib import Path

import cv2

from queue_analytics.synthetic.render import SceneRenderer
from queue_analytics.synthetic.scenes import SceneSpec, scenes
from queue_analytics.synthetic.truth import truth


def _entry(scene: SceneSpec, output: Path) -> dict[str, object]:
    video = output / f"{scene.scene_id}.mp4"
    annotation = output / f"{scene.scene_id}.truth.json"
    renderer = SceneRenderer(scene)
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter.fourcc(*"mp4v"), scene.fps, (scene.width, scene.height))
    try:
        if not writer.isOpened():
            raise RuntimeError("MP4 writer unavailable")
        for index in range(scene.frames):
            writer.write(renderer.frame(index))
    finally:
        writer.release()
    data = truth(scene)
    annotation.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    with video.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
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
        "conditions": scene.conditions,
        "split": scene.split,
        "license": "authored synthetic, local evaluation",
        "annotation": "generated-from-script v1",
        "subjects": "faceless drawn actors",
        "expectedIn": 0,
        "expectedOut": 0,
    }


def generate(output: Path, suite: tuple[SceneSpec, ...]) -> None:
    output.mkdir(parents=True, exist_ok=True)
    entries = [_entry(scene, output) for scene in suite]
    (output / "manifest.json").write_text(
        json.dumps({"schemaVersion": 1, "clips": entries}, indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    generate(args.output, scenes())


if __name__ == "__main__":
    main()
