"""Scan the working tree for secrets and personal machine paths. Prints PATH:LINE RULE-ID only, never the match.

Usage: python tools/scan_secrets.py [root]. Exit code 1 when anything is found. The rules are proven by synthetic
positive and negative controls in backend/tests/test_secret_scan.py. Git history: this repository has no commits yet,
so there is no history to scan; rerun this against the full history once commits exist (for example in CI).
"""

import re
import sys
from collections.abc import Iterator
from pathlib import Path

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "dist",
    "models",
    "coverage",
    "htmlcov",
    "test-results",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".vite",
}
SKIP_SUFFIXES = {".mp4", ".onnx", ".png", ".jpg", ".db", ".pyc"}
SKIP_FILES = {"package-lock.json"}  # integrity hashes, not secrets
MAX_BYTES = 2_000_000

RULES: dict[str, re.Pattern[str]] = {
    "private-key": re.compile(
        r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |)PRIVATE KEY-----"
    ),
    "aws-access-key-id": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "github-token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    "slack-token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    "secret-assignment": re.compile(
        r"(?i)(?:api[_-]?key|secret|token|passwd|password)\s*[:=]\s*['\"][A-Za-z0-9/+_\-]{16,}['\"]"
    ),
    # A personal machine path in shared files (the bracket keeps this file from matching itself).
    "personal-path": re.compile(
        r"(?i)(?:[C]:\\Users\\|[E]:\\New repos|/home/[a-z0-9_]+/)"
    ),
}


def files(root: Path) -> Iterator[Path]:
    for path in root.rglob("*"):
        if (
            not path.is_file()
            or path.name in SKIP_FILES
            or path.suffix.lower() in SKIP_SUFFIXES
        ):
            continue
        parts = set(path.relative_to(root).parts)
        if parts & SKIP_DIRS or any(
            p.startswith(".tmp") for p in path.relative_to(root).parts
        ):
            continue
        if path.stat().st_size <= MAX_BYTES:
            yield path


def scan(root: Path) -> list[tuple[str, int, str]]:
    found: list[tuple[str, int, str]] = []
    for path in files(root):
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            for rule, pattern in RULES.items():
                if pattern.search(line):
                    found.append((path.relative_to(root).as_posix(), number, rule))
    return found


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    root = Path(args[0]) if args else Path.cwd()
    findings = scan(root)
    for path, number, rule in findings:
        sys.stdout.write(f"{path}:{number} {rule}\n")
    sys.stdout.write(f"{len(findings)} finding(s) in {root.name}\n")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
