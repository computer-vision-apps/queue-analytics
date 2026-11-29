"""The owner's backup commands preserve a usable prior snapshot."""
import hashlib
from pathlib import Path

import pytest
from test_recovery_store import prepared

from queue_analytics.store.backup import BackupError, backup, main, restore, verify
from queue_analytics.store.db import Database, SchemaTooNewError


# Scenario [REL-03] (docs/test-scenarios.md)
def test_backup_cli_checks_snapshot_and_leaves_previous_copy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path, _, repo, run = prepared(tmp_path)
    output = tmp_path / "backup.db"
    assert main(["backup", "--db", str(path), "--to", str(output)]) == 0
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    assert main(["verify", str(output)]) == 0
    assert "queue_runs" in capsys.readouterr().out
    assert main(["backup", "--db", str(path), "--to", str(output)]) == 1
    assert "refused" in capsys.readouterr().err
    repo.finish(run, "COMPLETED")
    assert main(["backup", "--db", str(path), "--to", str(output), "--overwrite"]) == 0
    assert hashlib.sha256(output.with_suffix(".db.previous").read_bytes()).hexdigest() == digest
    recovered = tmp_path / "recovered.db"
    assert main(["restore", "--from", str(output), "--db", str(recovered)]) == 0
    with Database(recovered).connect() as db:
        assert db.execute("SELECT status FROM queue_runs").fetchone()[0] == "COMPLETED"


def test_refusal_preserves_target_on_missing_same_path_or_later_schema(tmp_path: Path) -> None:
    path, db, _, _ = prepared(tmp_path)
    with pytest.raises(BackupError, match="database itself"):
        backup(path, path)
    with pytest.raises(BackupError, match="not found"):
        verify(tmp_path / "missing.db")
    with pytest.raises(BackupError, match="backup itself"):
        restore(path, path)
    with db.connect() as conn:
        conn.execute("PRAGMA user_version = 999")
    with pytest.raises(SchemaTooNewError):
        verify(path)
    with pytest.raises(SchemaTooNewError):
        db.migrate()
