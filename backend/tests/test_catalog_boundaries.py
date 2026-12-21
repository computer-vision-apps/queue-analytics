"""Catalog trust is checked before any decoder sees a registered sample."""

import hashlib
import json
from pathlib import Path

import pytest
from test_http_workflow import ROOT

from queue_analytics.catalog import Catalog, CatalogError


# Scenario [RUN-02] [SEC-03] (docs/testing.md)
def test_catalog_explains_absent_oversized_and_corrupt_manifest(tmp_path: Path) -> None:
    path = tmp_path / "manifest.json"
    assert Catalog.load(tmp_path).problem == "samples manifest not found: run the sample generator"
    path.write_bytes(b"x" * 1_000_001)
    assert Catalog.load(tmp_path).problem == "samples manifest is too large"
    path.write_bytes(b"{ broken")
    assert Catalog.load(tmp_path).problem == "samples manifest is malformed"


def test_catalog_refuses_out_of_folder_and_over_limit_media(tmp_path: Path) -> None:
    raw = json.loads((ROOT / "samples/manifest.json").read_text(encoding="utf-8"))
    entry = raw["clips"][0]
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"clips": [{**entry, "file": "../outside.mp4"}, entry]}), encoding="utf-8")
    clip_file = tmp_path / entry["file"]
    clip_file.write_bytes(b"")
    catalog = Catalog.load(tmp_path)
    assert len(catalog.clips) == 1
    with pytest.raises(CatalogError, match="unknown sample"):
        catalog.get("missing")
    clip = catalog.get("orderly")
    with pytest.raises(CatalogError, match="byte limit"):
        catalog.verify(clip)
    clip_file.write_bytes(b"corrupt")
    with pytest.raises(CatalogError, match="byte limit"):
        catalog.verify(clip, max_bytes=2)


def test_catalog_verifies_playback_separately_and_supports_legacy_entries(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    original = tmp_path / "source.mp4"
    webm = tmp_path / "source.webm"
    original.write_bytes(b"analysis bytes")
    webm.write_bytes(b"playback bytes")
    raw = json.loads((ROOT / "samples/manifest.json").read_text(encoding="utf-8"))
    original_entry = {**raw["clips"][0], "file": original.name, "sha256": hashlib.sha256(b"analysis bytes").hexdigest()}
    original_entry.pop("playback", None)
    manifest.write_text(json.dumps({"clips": [original_entry]}), encoding="utf-8")
    assert Catalog.verify(Catalog.load(tmp_path).get("orderly"), playback=True) == original

    playback = {"file": webm.name, "sha256": hashlib.sha256(b"playback bytes").hexdigest()}
    manifest.write_text(json.dumps({"clips": [{**original_entry, "playback": playback}]}), encoding="utf-8")
    clip = Catalog.load(tmp_path).get("orderly")
    assert Catalog.verify(clip) == original
    assert Catalog.verify(clip, playback=True) == webm
    webm.write_bytes(b"different bytes")
    with pytest.raises(CatalogError, match="manifest hash"):
        Catalog.verify(clip, playback=True)
