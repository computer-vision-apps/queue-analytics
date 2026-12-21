"""Regenerating samples must not rewrite the tracked analysis evidence just because a browser copy encodes anew."""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path

from queue_analytics.catalog import Catalog
from queue_analytics.synthetic.generate import generate
from queue_analytics.synthetic.scenes import SceneSpec, scenes


def suite() -> tuple[SceneSpec, ...]:
    return (dataclasses.replace(scenes()[0], frames=12),)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def playable(folder: Path) -> Path:
    catalog = Catalog.load(folder)
    return Catalog.verify(catalog.get(suite()[0].scene_id), playback=True)


def paths(folder: Path) -> tuple[Path, Path, Path]:
    name = suite()[0].scene_id
    return folder / "manifest.json", folder / f"{name}.webm", folder / "playback.json"


# Scenario [REL-06] (docs/testing.md)
def test_the_manifest_holds_only_stable_evidence_and_a_second_run_changes_nothing(tmp_path: Path) -> None:
    manifest, webm, sidecar = paths(tmp_path)
    generate(tmp_path, suite(), playback=True)
    first = manifest.read_bytes(), webm.read_bytes(), sidecar.read_bytes()
    assert "playback" not in json.loads(first[0])["clips"][0]
    generate(tmp_path, suite(), playback=True)
    assert (manifest.read_bytes(), webm.read_bytes(), sidecar.read_bytes()) == first
    assert playable(tmp_path) == webm


def test_a_missing_browser_copy_is_rebuilt_without_touching_the_manifest(tmp_path: Path) -> None:
    manifest, webm, sidecar = paths(tmp_path)
    generate(tmp_path, suite(), playback=True)
    before = manifest.read_bytes()
    webm.unlink()
    generate(tmp_path, suite(), playback=True)
    assert manifest.read_bytes() == before
    assert json.loads(sidecar.read_text(encoding="utf-8"))["clips"][suite()[0].scene_id]["sha256"] == digest(webm)
    assert playable(tmp_path) == webm


def test_hand_recorded_playback_hashes_and_files_are_left_exactly_as_they_were(tmp_path: Path) -> None:
    manifest, webm, _sidecar = paths(tmp_path)
    generate(tmp_path, suite(), playback=True)
    # An operator's manifest with embedded playback metadata, in their own formatting, describing an earlier
    # encode that this machine would not reproduce.
    webm.write_bytes(b"an earlier browser copy")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["clips"][0]["playback"] = {"file": webm.name, "sha256": digest(webm)}
    manifest.write_text(json.dumps(data, indent=4), encoding="utf-8")
    (tmp_path / "playback.json").unlink(missing_ok=True)
    kept = manifest.read_bytes(), webm.read_bytes()
    generate(tmp_path, suite(), playback=True)
    assert (manifest.read_bytes(), webm.read_bytes()) == kept
    assert playable(tmp_path) == webm


def test_changed_analysis_evidence_is_still_written(tmp_path: Path) -> None:
    manifest, _webm, _sidecar = paths(tmp_path)
    generate(tmp_path, suite(), playback=True)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["clips"][0]["sha256"] = "0" * 64
    manifest.write_text(json.dumps(data), encoding="utf-8")
    generate(tmp_path, suite(), playback=True)
    written = json.loads(manifest.read_text(encoding="utf-8"))["clips"][0]["sha256"]
    assert written == digest(tmp_path / f"{suite()[0].scene_id}.mp4")


def test_a_playback_record_for_different_footage_is_ignored(tmp_path: Path) -> None:
    manifest, webm, sidecar = paths(tmp_path)
    generate(tmp_path, suite(), playback=True)
    record = json.loads(sidecar.read_text(encoding="utf-8"))
    record["clips"][suite()[0].scene_id] |= {"sha256": "1" * 64, "sourceSha256": "2" * 64}
    sidecar.write_text(json.dumps(record), encoding="utf-8")
    assert Catalog.load(tmp_path).get(suite()[0].scene_id).playback is None
    sidecar.write_text("not json", encoding="utf-8")
    assert Catalog.load(tmp_path).get(suite()[0].scene_id).playback is None
    assert Catalog.load(tmp_path).problem is None
    assert manifest.is_file()
    assert webm.is_file()
