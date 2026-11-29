"""The secret scanner is only believable if it provably finds planted secrets and stays quiet on clean text."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "scan_secrets.py"


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("scan_secrets", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCAN = load()

# Built at run time so this file itself never contains something that looks like a real secret.
POSITIVES = {
    "private-key": "-----BEGIN " + "RSA PRIVATE KEY-----",
    "aws-access-key-id": "key id is AKIA" + "ABCDEFGHIJKLMNOP",
    "github-token": "token gh" + "p_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8",
    "slack-token": "xox" + "b-123456789012-abcdefghij",
    "secret-assignment": 'api_key = "' + "abcd1234efgh5678ijkl" + '"',
    "personal-path": "C:" + "\\Users\\someone\\project",
}


@pytest.mark.parametrize(
    ("rule", "line"), list(POSITIVES.items()), ids=list(POSITIVES)
)  # ids are rule names, never the text
def test_each_rule_finds_a_planted_secret(tmp_path: Path, rule: str, line: str) -> None:
    (tmp_path / "planted.txt").write_text(f"first line\n{line}\n", encoding="utf-8")
    assert SCAN.scan(tmp_path) == [("planted.txt", 2, rule)]


def test_clean_text_produces_no_findings(tmp_path: Path) -> None:
    (tmp_path / "clean.md").write_text(
        "Set the token in your secret store.\npassword = os.environ['X']\nsee https://example.org/path\n",
        encoding="utf-8",
    )
    assert SCAN.scan(tmp_path) == []


def test_findings_never_include_the_secret_itself(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    secret = POSITIVES["github-token"]
    (tmp_path / "x.txt").write_text(secret, encoding="utf-8")
    assert SCAN.main([str(tmp_path)]) == 1
    output = capsys.readouterr().out
    assert "x.txt:1 github-token" in output
    assert "a1B2c3D4" not in output


def test_dependency_and_build_folders_are_skipped(tmp_path: Path) -> None:
    for folder in ("node_modules", ".venv", "dist", ".git", ".tmp-eval"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "f.txt").write_text(POSITIVES["private-key"], encoding="utf-8")
    assert SCAN.scan(tmp_path) == []


def test_the_working_tree_of_this_repository_is_clean() -> None:
    assert SCAN.scan(Path(__file__).resolve().parents[2]) == []
