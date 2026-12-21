"""Run history remains durable across replay, backups and retention."""

import time
from pathlib import Path

import pytest

from queue_analytics.domain.engine import Outcome, Reading, Transition
from queue_analytics.store.backup import BackupError, backup, restore
from queue_analytics.store.db import Database
from queue_analytics.store.read import ReadModel
from queue_analytics.store.repo import Progress, Repository


def prepared(root: Path) -> tuple[Path, Database, Repository, str]:
    file = root / "original.db"
    db = Database(file)
    db.migrate()
    repo = Repository(db)
    queue = repo.create_queue("{}", 3, owner="")
    run = repo.create_run(repo.queue(queue, owner=""), "clip hash", 1, limit=3)
    return file, db, repo, run


# Scenario [REL-02] (docs/testing.md)
def test_replayed_transition_and_verified_backup_have_one_event(tmp_path: Path) -> None:
    path, db, repo, run = prepared(tmp_path)
    event = Transition(18, Outcome.ENTERED_QUEUE, 20, 2, 0.83)
    checkpoint = Progress(5, 2, Reading(1, (event,), 0.83))
    repo.checkpoint(run, checkpoint, 10)
    repo.checkpoint(run, checkpoint, 10)
    repo.finish(run, "COMPLETED", events=[event])
    before = [dict(r) for r in ReadModel(db).events(run, 10, 0)]
    assert len(before) == 1
    saved = tmp_path / "snapshot.db"
    recovered = tmp_path / "restored.db"
    backup(path, saved)
    restore(saved, recovered)
    assert [dict(r) for r in ReadModel(Database(recovered)).events(run, 10, 0)] == before


# Scenario [REL-03] (docs/testing.md)
def test_backup_rejects_foreign_and_corrupt_files_without_touching_target(tmp_path: Path) -> None:
    path, db, _repo, run = prepared(tmp_path)
    bad = tmp_path / "foreign.db"
    with Database(bad).connect() as foreign:
        foreign.execute("CREATE TABLE foreign_table(id INT)")
    with pytest.raises(BackupError):
        restore(bad, path, overwrite=True)
    corrupt = tmp_path / "corrupt.db"
    corrupt.write_bytes(b"invalid database")
    with pytest.raises(BackupError):
        restore(corrupt, path, overwrite=True)
    assert ReadModel(db).summary(run, owner="").run["status"] == "RUNNING"


# Scenario [REL-04] (docs/testing.md)
def test_retention_reaps_expired_terminal_run_only(tmp_path: Path) -> None:
    _, db, repo, old = prepared(tmp_path)
    repo.finish(old, "COMPLETED")
    with db.connect() as conn:
        queue = conn.execute("SELECT queue_id FROM queue_runs").fetchone()[0]
        conn.execute("UPDATE queue_runs SET ended=? WHERE id=?", (time.time() - 31 * 86400, old))
    new = repo.create_run(repo.queue(queue, owner=""), "same hash", 1, limit=3)
    repo.recover(30)
    rows = repo.list_runs(10, 0, owner="")
    assert [(r["id"], r["status"]) for r in rows] == [(new, "INTERRUPTED")]
