"""A restore must preserve a database while a live connection has unmerged WAL data."""

from pathlib import Path

import pytest
from test_recovery_store import prepared

from queue_analytics.store.backup import BackupError, backup, restore


def test_restore_refuses_unmerged_wal_and_missing_source(tmp_path: Path) -> None:
    path, db, _repo, run = prepared(tmp_path)
    saved = tmp_path / "saved.db"
    backup(path, saved)
    with db.connect() as active:
        active.execute("UPDATE queue_runs SET speed=2 WHERE id=?", (run,))
        active.commit()
        assert path.with_suffix(".db-wal").stat().st_size > 0
        with pytest.raises(BackupError, match="unmerged"):
            restore(saved, path, overwrite=True)
        assert active.execute("SELECT speed FROM queue_runs WHERE id=?", (run,)).fetchone()[0] == 2
    with pytest.raises(BackupError, match="not found"):
        backup(tmp_path / "missing.db", saved)
