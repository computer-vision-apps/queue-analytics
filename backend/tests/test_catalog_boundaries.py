"""Catalog trust is checked before any decoder sees a registered sample."""

import json
from pathlib import Path

import pytest
from test_http_workflow import ROOT

from queue_analytics.catalog import Catalog, CatalogError


# Scenario [RUN-02] [SEC-03] (docs/test-scenarios.md)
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
