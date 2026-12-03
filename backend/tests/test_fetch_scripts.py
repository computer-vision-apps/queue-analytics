"""Verify dataset fetch scripts, SHA-256 verification, and frozen real split integrity."""

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, file_name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / file_name)
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_fetch_clips_verify_reports_missing_and_mismatched(tmp_path: Path) -> None:
    clips = _load("fetch_clips", "fetch_clips.py")
    assert len(clips.CLIPS) >= 5
    assert {c["split"] for c in clips.CLIPS} == {"train", "test"}
    assert clips.main(["--verify", "--out", str(tmp_path)]) == 1
    first = clips.CLIPS[0]
    (tmp_path / f"{first['id']}.webm").write_bytes(b"corrupt")
    assert clips.main(["--verify", "--out", str(tmp_path)]) == 1


def test_fetch_mot17_verify_reports_missing_and_mismatched(tmp_path: Path) -> None:
    mot17 = _load("fetch_mot17", "fetch_mot17.py")
    assert len(mot17.ARTIFACTS) >= 3
    assert mot17.main(["--verify", "--out", str(tmp_path)]) == 1
    (tmp_path / mot17.ARTIFACTS[0]["id"]).write_bytes(b"wrong")
    assert mot17.main(["--verify", "--out", str(tmp_path)]) == 1


def test_real_truth_split_is_frozen_and_disjoint() -> None:
    truth = json.loads((ROOT / "evaluation" / "real_truth.json").read_text(encoding="utf-8"))
    by_split = {"train": set(), "test": set()}
    for clip in truth["clips"]:
        by_split[clip["split"]].add(clip["id"])
        assert clip["lengthsBySecond"]
    assert by_split["train"]
    assert by_split["test"]
    assert by_split["train"].isdisjoint(by_split["test"])


def test_shebang_scripts_have_executable_git_mode() -> None:
    git = shutil.which("git")
    assert git is not None
    listed = subprocess.run(
        [git, "-C", str(ROOT), "ls-files", "-s", "tools"],
        capture_output=True,
        text=True,
        check=True,
    )
    modes = {}
    for line in listed.stdout.splitlines():
        meta, path = line.split("\t", 1)
        modes[path] = meta.split()[0]
    for path in sorted((ROOT / "tools").glob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        first_line = path.read_text(encoding="utf-8").splitlines()[0]
        if first_line.startswith("#!"):
            assert modes.get(rel) == "100755", f"{rel} has shebang but git mode is {modes.get(rel)}"
