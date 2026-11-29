"""Prove that named scenarios catch temporary regressions in an isolated source copy."""

import os
import shutil
import subprocess  # ruff: ignore[suspicious-subprocess-import] - trusted local pytest command
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "backend/src/queue_analytics"


@dataclass(frozen=True, slots=True)
class Mutation:
    name: str
    path: str
    before: str
    changed: str
    scenario: str


MUTATIONS = (
    Mutation("polygon simplicity", "domain/region.py", " or not _simple(polygon)", "",
             "backend/tests/test_queue_region.py::test_invalid_polygon_is_refused"),
    Mutation("membership hysteresis", "domain/engine.py", "stable_frames: int = 2", "stable_frames: int = 1",
             "backend/tests/test_queue_engine.py::test_edge_brushing_and_walk_past_never_join"),
    Mutation("event dedupe", "store/repo.py", " ON CONFLICT(event_id) DO NOTHING", "",
             "backend/tests/test_recovery_store.py::test_replayed_transition_and_verified_backup_have_one_event"),
    Mutation("stopped freshness", "api/present.py", '"INTERRUPTED", "STOPPED", "FAILED"', '"INTERRUPTED", "FAILED"',
             "backend/tests/test_run_failures.py::test_active_configuration_cannot_be_removed_and_stop_is_idempotent"),
    Mutation("CSV formula quoting", "api/runs.py", """return "'" + value""", "return value",
             "backend/tests/test_http_workflow.py::test_full_run_and_aggregate_export"),
)


def check(copy: Path, mutation: Mutation) -> bool:
    source = copy / "queue_analytics" / mutation.path
    before = source.read_bytes()
    match, changed = mutation.before.encode(), mutation.changed.encode()
    if match not in before:
        raise RuntimeError(f"mutation anchor unavailable: {mutation.name}")
    try:
        source.write_bytes(before.replace(match, changed, 1))
        result = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true] - trusted interpreter and test names
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", mutation.scenario],
            cwd=ROOT,
            env={**os.environ, "PYTHONPATH": str(copy), "PYTHONDONTWRITEBYTECODE": "1"},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=40,
            check=False,
        )
        caught = result.returncode == 1
        sys.stdout.write(f"{'CAUGHT' if caught else 'MISS'} {mutation.name} (pytest exit {result.returncode})\n")
        return caught
    finally:
        source.write_bytes(before)


def main() -> int:
    scratch = ROOT / ".tmp"
    scratch.mkdir(exist_ok=True)
    if scratch.resolve().parent != ROOT:
        raise RuntimeError("mutation scratch must stay inside the project")
    with TemporaryDirectory(prefix="mutations-", dir=scratch) as directory:
        copy = Path(directory).resolve()
        if copy.parent != scratch.resolve():
            raise RuntimeError("unexpected mutation destination")
        shutil.copytree(PACKAGE, copy / "queue_analytics", ignore=shutil.ignore_patterns("__pycache__"))
        caught = sum(check(copy, mutation) for mutation in MUTATIONS)
    sys.stdout.write(f"Total: {caught}/{len(MUTATIONS)} mutations caught\n")
    return int(caught != len(MUTATIONS))


if __name__ == "__main__":
    sys.exit(main())
