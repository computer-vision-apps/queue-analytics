"""Records where a measurement was taken. Numbers without this context are not evidence."""

import datetime
import hashlib
import platform
import shutil
import subprocess  # ruff: ignore[suspicious-subprocess-import] - only to ask git for the revision, argument list
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import psutil

_GIT_TIMEOUT_SECONDS = 10


def _git(git: str, root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    command = [git, "-C", str(root), *args]
    return subprocess.run(command, capture_output=True, text=True, timeout=_GIT_TIMEOUT_SECONDS, check=False)  # ruff: ignore[subprocess-without-shell-equals-true]


def _revision(root: Path) -> str:
    git = shutil.which("git")  # a full path, never a name resolved by the shell
    if git is None:
        return "unknown"
    try:
        head = _git(git, root, "rev-parse", "--short", "HEAD")
        dirty = _git(git, root, "status", "--porcelain")
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    base = head.stdout.strip() if head.returncode == 0 and head.stdout.strip() else "no-commits"
    return f"{base}{'+uncommitted' if dirty.stdout.strip() else ''}"


# The files whose behaviour decides a count. Their hashes tie a measurement to the code that produced it.
COUNTING_SOURCES = (
    "domain/geometry.py",
    "domain/engine.py",
    "domain/region.py",
    "vision/motion.py",
    "vision/exposure.py",
    "vision/tracker.py",
    "vision/sort_tracker.py",
    "vision/byte_tracker.py",
    "vision/reference.py",
    "vision/pipeline.py",
    "vision/yolox.py",
)


def fingerprint(base: Path, names: tuple[str, ...]) -> dict[str, str]:
    """SHA-256 of each named file under ``base``."""
    return {name: hashlib.sha256((base / name).read_bytes()).hexdigest() for name in names}


def describe(root: Path, command: str) -> dict[str, Any]:
    return {
        "countingSources": fingerprint(Path(__file__).resolve().parents[1], COUNTING_SOURCES),
        "date": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "command": command.replace(str(root), "<repo>"),  # a personal machine path does not belong in shared evidence
        "revision": _revision(root),
        "os": platform.platform(),
        "cpu": platform.processor(),
        "logicalCores": psutil.cpu_count(logical=True),
        "ramGb": round(psutil.virtual_memory().total / 1e9, 1),
        "gpu": "none used (CPU only)",
        "python": sys.version.split()[0],
        "opencv": cv2.__version__,
        "numpy": np.__version__,
    }
