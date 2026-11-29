"""Exercise the sealing workflow on a tiny alternate fixture, leaving the real sealed split untouched."""

import json
import sys
from pathlib import Path

import pytest
from test_http_workflow import ROOT

from queue_analytics.catalog import Catalog
from queue_analytics.evaluation import sealed
from queue_analytics.evaluation.environment import COUNTING_SOURCES, fingerprint
from queue_analytics.synthetic.scenes import FPS, SceneSpec


def test_one_time_protocol_on_disjoint_scratch_scene(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    current = fingerprint(ROOT / "backend/src/queue_analytics", COUNTING_SOURCES)
    freeze = tmp_path / "freeze.json"
    freeze.write_text(json.dumps({"sources": current}), encoding="utf-8")
    output = tmp_path / "only-harness"
    monkeypatch.setattr(sys, "argv", ["sealed", "--freeze", str(freeze), "--out", str(output)])
    monkeypatch.setattr(sealed, "sealed_scenes", lambda: (
        SceneSpec("harness", FPS, 18, 910, (), width=160, height=90, split="sealed"),
    ))
    sealed.main()
    result = output / "results.json"
    before = result.read_bytes()
    assert json.loads(before)["scenes"][0]["scene"] == "harness"
    assert Catalog.load(output / "samples").get("harness").available
    with pytest.raises(FileExistsError):
        sealed.main()
    assert result.read_bytes() == before


def test_real_sealed_definitions_are_distinct_from_base_scenes() -> None:
    sealed_ids = {scene.scene_id for scene in sealed.sealed_scenes()}
    assert len(sealed_ids) >= 3
    assert all(name.startswith("sealed_") for name in sealed_ids)
