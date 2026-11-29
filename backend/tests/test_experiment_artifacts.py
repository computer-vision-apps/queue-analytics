"""Validate the renderer and benchmark evidence on independently generated small clips."""

import json
import sys
from itertools import islice
from pathlib import Path

import pytest

from queue_analytics.catalog import Catalog
from queue_analytics.evaluation import experiments, report, sealed
from queue_analytics.evaluation.environment import COUNTING_SOURCES, fingerprint
from queue_analytics.evaluation.experiments import Variant, measure
from queue_analytics.settings import Settings
from queue_analytics.synthetic.generate import generate
from queue_analytics.synthetic.scenes import FPS, SceneSpec, checkout, scenes
from queue_analytics.synthetic.truth import labels

ROOT = Path(__file__).resolve().parents[2]


def test_truth_has_known_events_and_the_count_in_each_frame() -> None:
    scene = scenes()[0]
    events, lengths = labels(scene)
    assert [e.outcome for e in events] == [
        "ENTERED_QUEUE", "REACHED_SERVICE", "ENTERED_QUEUE", "REACHED_SERVICE"
    ]
    assert len(lengths) == scene.frames
    assert max(lengths) == 1
    assert lengths[0] == lengths[-1] == 0
    assert sum(e.dwell is not None for e in events) == 2


# Scenario [EVA-01] (docs/test-scenarios.md)
def test_small_video_comparison_produces_readable_evidence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sample = tmp_path / "samples"
    suite = (
        SceneSpec("small", FPS, 112, 20, (checkout(9, 1, 5, .74),), width=320, height=180, split="tuning"),
        SceneSpec("blocked", FPS, 30, 25, (), width=320, height=180, obstruction=(12, 24)),
    )
    generate(sample, suite)
    settings = Settings.from_env({"QUEUE_ANALYTICS_SAMPLES_DIR": str(sample)}, root=ROOT)
    catalog = Catalog.load(sample)
    for scene in suite:
        clip = catalog.get(scene.scene_id)
        catalog.verify(clip)
        measured = measure(scene, clip, Variant("frozen", "frozen"), settings)
        assert measured["scene"] == scene.scene_id
        assert measured["p95Ms"] > 0
        assert measured["usableSamples"] < measured["sampledSeconds"]
    original_frames = experiments.iter_frames
    with monkeypatch.context() as truncated:
        truncated.setattr(
            experiments, "iter_frames", lambda path, limits, **kw: islice(original_frames(path, limits, **kw), FPS)
        )
        measured = measure(suite[0], catalog.get("small"), Variant("frozen", "frozen"), settings)
        assert measured["sampledSeconds"] == 10
        assert measured["usableSamples"] == 0
        assert [sample["unavailableReason"] for sample in measured["observations"]] == [
            "calibrating", *(["not_decoded"] * 9),
        ]
    monkeypatch.setattr(experiments, "scenes", lambda: suite)
    monkeypatch.setenv("QUEUE_ANALYTICS_SAMPLES_DIR", str(sample))
    output = tmp_path / "output"
    monkeypatch.setattr(sys, "argv", ["experiments", "--out", str(output), "--sweeps"])
    experiments.main()
    data = json.loads((output / "results.json").read_text(encoding="utf-8"))
    assert {row["split"] for row in data["scenes"]} == {"tuning", "held-out"}
    assert data["environment"]["countingSources"] == fingerprint(ROOT / "backend/src/queue_analytics", COUNTING_SOURCES)
    assert all("dwellErrorP90" in row for row in data["scenes"])
    result = output / "report.md"
    monkeypatch.setattr(sys, "argv", ["report", str(output / "results.json"), str(result)])
    report.main()
    text = result.read_text(encoding="utf-8")
    assert "## Tuning" in text
    assert "## Held-out" in text


def test_sealed_command_refuses_changed_counting_code(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    freeze = tmp_path / "freeze.json"
    freeze.write_text(json.dumps({"sources": {"domain/engine.py": "wrong"}}), encoding="utf-8")
    output = tmp_path / "sealed"
    monkeypatch.setattr(sys, "argv", ["sealed", "--freeze", str(freeze), "--out", str(output)])
    with pytest.raises(SystemExit):
        sealed.main()
    assert not output.exists()
