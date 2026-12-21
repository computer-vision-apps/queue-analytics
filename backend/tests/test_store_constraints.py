"""Late edits, duplicate events and bounded history use real SQLite transactions."""

from pathlib import Path

import pytest
from test_recovery_store import prepared

from queue_analytics.domain.engine import Outcome, Reading, Transition
from queue_analytics.store.read import ReadModel
from queue_analytics.store.repo import ConflictError, LimitError, NotFoundError, Progress


# Scenario [REL-02] [RUN-04] (docs/testing.md)
def test_rejected_event_batch_is_atomic_and_repeatable(tmp_path: Path) -> None:
    _, db, repo, run = prepared(tmp_path)
    one = Transition(1, Outcome.ENTERED_QUEUE, 1, 1, .8)
    two = Transition(2, Outcome.ENTERED_QUEUE, 2, 1, .8)
    with pytest.raises(LimitError):
        repo.checkpoint(run, Progress(1, 1, Reading(2, (one, two), .8)), 1)
    assert ReadModel(db).summary(run, owner="").health is None
    assert ReadModel(db).events(run, 10, 0) == []
    repo.checkpoint(run, Progress(1, 1, Reading(1, (one,), .8)), 1)
    assert len(ReadModel(db).events(run, 10, 0)) == 1


# Scenario [CFG-04] [CFG-05] [REL-01] (docs/testing.md)
def test_snapshot_survives_later_edits_restart_and_confirmed_removal(tmp_path: Path) -> None:
    _, _db, repo, run = prepared(tmp_path)
    original = repo.run(run, owner="")
    config = repo.queue(original["queue_id"], owner="")
    with pytest.raises(LimitError):
        repo.create_queue("{}", 1, owner="")
    with pytest.raises(LimitError):
        repo.create_run(config, "other", 1, limit=1)
    with pytest.raises(ConflictError):
        repo.delete_run(run, owner="")
    repo.update_queue(config["id"], 1, '{"name":"v2"}', owner="")
    with pytest.raises(ConflictError):
        repo.create_run(config, "clip hash", 1, limit=3)
    with pytest.raises(ConflictError):
        repo.resume(run, owner="")
    repo.recover(30)
    repo.resume(run, owner="")
    active = repo.run(run, owner="")
    assert active["config_version"] == 1
    assert active["config"] == original["config"]
    repo.finish(run, "COMPLETED")
    repo.delete_run(run, owner="")
    with pytest.raises(NotFoundError):
        repo.run(run, owner="")
