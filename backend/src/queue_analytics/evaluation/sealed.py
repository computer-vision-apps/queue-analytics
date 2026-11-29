"""Consume a single new sealed scene set after verifying the frozen counting sources."""

import argparse
import hashlib
import json
from pathlib import Path

from queue_analytics.catalog import Catalog
from queue_analytics.evaluation.environment import describe, fingerprint
from queue_analytics.evaluation.experiments import Variant, measure
from queue_analytics.settings import Settings
from queue_analytics.synthetic.generate import generate
from queue_analytics.synthetic.scenes import FPS, SceneSpec, actor, checkout


def sealed_scenes() -> tuple[SceneSpec, ...]:
    return (
        SceneSpec(
            "sealed_staggered",
            FPS,
            228,
            18051,
            (
                checkout(3, 1, 13, 0.755),
                checkout(7, 3, 15, 0.855),
                actor(9, (5, 0.13, 0.56), (6, 0.3, 0.56), (11, 0.33, 0.51), (15, 0.42, 0.40)),
            ),
            split="sealed",
            conditions=("staggered shuffles", "side exit"),
        ),
        SceneSpec(
            "sealed_exposure",
            FPS,
            198,
            18079,
            (checkout(4, 2, 9, 0.71), checkout(6, 5, 12, 0.81)),
            noise_sigma=12.5,
            lighting=((0, 0.97), (48, 0.85), (117, 1.13), (197, 1.00)),
            split="sealed",
            conditions=("exposure drift", "sensor noise"),
        ),
        SceneSpec(
            "sealed_interrupted",
            FPS,
            216,
            18109,
            (checkout(1, 2, 9, 0.77), checkout(5, 2.3, 12, 0.79)),
            obstruction=(104, 126),
            split="sealed",
            conditions=("overlap", "covered at till"),
        ),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--freeze", type=Path, required=True)
    args = parser.parse_args()
    freeze = json.loads(args.freeze.read_text(encoding="utf-8"))
    package = Path(__file__).resolve().parents[1]
    sources = freeze["sources"]
    if fingerprint(package, tuple(sources)) != sources:
        parser.error("counting source no longer matches the freeze")
    output = args.out
    output.mkdir(parents=True, exist_ok=True)
    with (output / "sealed-started.json").open("x", encoding="utf-8") as file:
        json.dump(freeze, file, indent=2)
    suite = sealed_scenes()
    assets = output / "samples"
    generate(assets, suite)
    settings = Settings.from_env()
    catalog = Catalog.load(assets)
    observed = []
    for scene in suite:
        clip = catalog.get(scene.scene_id)
        catalog.verify(clip)
        observed.append(measure(scene, clip, Variant("frozen", "frozen"), settings))
    if fingerprint(package, tuple(sources)) != sources:
        parser.error("counting source changed during the sealed evaluation")
    result = {
        "environment": describe(Path.cwd(), "python -m queue_analytics.evaluation.sealed"),
        "freeze": freeze,
        "manifestHash": hashlib.sha256((assets / "manifest.json").read_bytes()).hexdigest(),
        "scenes": observed,
    }
    with (output / "results.json").open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2)
        file.write("\n")


if __name__ == "__main__":
    main()
