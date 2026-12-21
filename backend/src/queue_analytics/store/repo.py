"""SQLite ownership of queue snapshots, atomic frames and run lifecycle."""

import hashlib
import sqlite3
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from queue_analytics.domain.engine import Reading, Transition
from queue_analytics.store import operations
from queue_analytics.store.db import Database
from queue_analytics.store.operations import ConflictError, Kind, Operation

_REPLAY_DAYS = 1
_OWNED_RUN = "SELECT r.* FROM queue_runs r JOIN queue_configs q ON q.id=r.queue_id WHERE q.owner=?"


class NotFoundError(ValueError):
    pass


class LimitError(ValueError):
    pass


class VersionConflict(ConflictError):
    pass


def found(row: sqlite3.Row | None) -> sqlite3.Row:
    if row is None:
        raise NotFoundError("resource not found")
    return row


@dataclass(frozen=True, slots=True)
class Progress:
    index: int
    seconds: float
    reading: Reading


def event_id(run: str, event: Transition) -> str:
    return hashlib.sha256(f"{run}:{event.track}:{event.version}".encode("ascii")).hexdigest()


def owned_run(db: sqlite3.Connection, run: str, owner: str) -> sqlite3.Row:
    """The run, only if its queue belongs to `owner`; anyone else's looks exactly like a missing one."""
    return found(db.execute(f"{_OWNED_RUN} AND r.id=?", (owner, run)).fetchone())


def store_events(db: sqlite3.Connection, run: str, events: Sequence[Transition]) -> None:
    db.executemany(
        "INSERT INTO queue_transitions VALUES(?,?,?,?,?,?,?) ON CONFLICT(event_id) DO NOTHING",
        [(event_id(run, e), run, e.version, e.seconds, e.outcome.value, e.confidence, e.dwell) for e in events],
    )


class Repository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def recover(self, retention_days: int) -> None:
        now = time.time()
        with self.db.connect() as db:
            db.execute("UPDATE queue_runs SET status='INTERRUPTED',ended=? WHERE status='RUNNING'", (now,))
            db.execute("DELETE FROM queue_runs WHERE ended < ?", (now - retention_days * 86400,))
            db.execute("DELETE FROM operations WHERE created < ?", (now - _REPLAY_DAYS * 86400,))

    def replayed(self, owner: str, kind: Kind, operation: Operation | None) -> str | None:
        if operation is None:
            return None
        with self.db.connect() as db:
            return operations.lookup(db, owner, kind, operation)

    def queue(self, queue: str, *, owner: str) -> sqlite3.Row:
        with self.db.connect() as db:
            query = "SELECT * FROM queue_configs WHERE id=? AND owner=?"
            return found(db.execute(query, (queue, owner)).fetchone())

    def list_queues(self, limit: int, offset: int, *, owner: str) -> list[sqlite3.Row]:
        with self.db.connect() as db:
            query = "SELECT * FROM queue_configs WHERE owner=? ORDER BY rowid LIMIT ? OFFSET ?"
            return db.execute(query, (owner, limit, offset)).fetchall()

    def create_queue(
        self, payload: str, limit: int, *, owner: str,
        owner_limit: int | None = None, operation: Operation | None = None,
    ) -> str:
        queue = uuid.uuid4().hex
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if operation is not None and (prior := operations.lookup(db, owner, "queue", operation)):
                return prior
            mine = db.execute("SELECT count(*) FROM queue_configs WHERE owner=?", (owner,)).fetchone()[0]
            total = db.execute("SELECT count(*) FROM queue_configs").fetchone()[0]
            if total >= limit or (owner_limit is not None and mine >= owner_limit):
                raise LimitError("queue capacity reached")
            db.execute("INSERT INTO queue_configs(id,version,payload,owner) VALUES(?,1,?,?)", (queue, payload, owner))
            if operation is not None:
                operations.record(db, owner, "queue", operation, result=queue)
        return queue

    def update_queue(self, queue: str, version: int, payload: str, *, owner: str) -> None:
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            query = "SELECT version FROM queue_configs WHERE id=? AND owner=?"
            current = found(db.execute(query, (queue, owner)).fetchone())
            if current["version"] != version:
                raise VersionConflict("queue configuration changed")
            db.execute("UPDATE queue_configs SET version=version+1,payload=? WHERE id=?", (payload, queue))

    def delete_queue(self, queue: str, *, owner: str) -> None:
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            found(db.execute("SELECT id FROM queue_configs WHERE id=? AND owner=?", (queue, owner)).fetchone())
            if db.execute("SELECT 1 FROM queue_runs WHERE queue_id=? AND status='RUNNING'", (queue,)).fetchone():
                raise ConflictError("queue has an active run")
            db.execute("DELETE FROM queue_configs WHERE id=?", (queue,))

    def run(self, run: str, *, owner: str) -> sqlite3.Row:
        with self.db.connect() as db:
            return owned_run(db, run, owner)

    def list_runs(self, limit: int, offset: int, *, owner: str) -> list[sqlite3.Row]:
        with self.db.connect() as db:
            query = f"{_OWNED_RUN} ORDER BY r.created DESC LIMIT ? OFFSET ?"
            return db.execute(query, (owner, limit, offset)).fetchall()

    def create_run(
        self, queue: sqlite3.Row, clip_hash: str, speed: float, *, limit: int, operation: Operation | None = None
    ) -> str:
        """Start a run of an already ownership-checked queue row."""
        run = uuid.uuid4().hex
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM queue_runs").fetchone()[0] >= limit:
                raise LimitError("run history capacity reached")
            current = found(db.execute("SELECT version FROM queue_configs WHERE id=?", (queue["id"],)).fetchone())
            if current["version"] != queue["version"]:
                raise ConflictError("queue configuration changed before the run started")
            db.execute(
                """INSERT INTO queue_runs(id,queue_id,config_version,config,clip_hash,status,speed,created)
                VALUES(?,?,?,?,?,'RUNNING',?,?)""",
                (run, queue["id"], queue["version"], queue["payload"], clip_hash, speed, time.time()),
            )
            if operation is not None:
                operations.record(db, queue["owner"], "run", operation, result=run)
        return run

    def resume(self, run: str, *, owner: str) -> None:
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            owned_run(db, run, owner)
            result = db.execute(
                "UPDATE queue_runs SET status='RUNNING',ended=NULL,error=NULL WHERE id=? AND status='INTERRUPTED'",
                (run,),
            )
            if not result.rowcount:
                raise ConflictError("only interrupted runs can resume")

    def checkpoint(self, run: str, progress: Progress, limit: int) -> None:
        reading = progress.reading
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            last = db.execute("SELECT * FROM processing_health WHERE run_id=?", (run,)).fetchone()
            if last is not None and progress.index <= last["frame"]:
                return
            store_events(db, run, reading.events)
            self._check_events(db, run, limit, reading.events)
            self._save_progress(db, run, progress, last)

    @staticmethod
    def _check_events(db: sqlite3.Connection, run: str, limit: int, events: Sequence[Transition]) -> None:
        if events and db.execute("SELECT count(*) FROM queue_transitions WHERE run_id=?", (run,)).fetchone()[0] > limit:
            raise LimitError("run event capacity reached")

    @staticmethod
    def _save_progress(db: sqlite3.Connection, run: str, progress: Progress, last: sqlite3.Row | None) -> None:
        reading = progress.reading
        now = time.time()
        last_usable = now if reading.length is not None else (last["last_usable"] if last else None)
        unusable = (last["unusable"] if last else 0) + int(reading.length is None)
        db.execute(
            """INSERT INTO processing_health VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(run_id) DO UPDATE SET frame=excluded.frame,seconds=excluded.seconds,updated=excluded.updated,
            last_usable=excluded.last_usable,length=excluded.length,confidence=excluded.confidence,
            unusable=excluded.unusable""",
            (run, progress.index, progress.seconds, now, last_usable, reading.length, reading.confidence, unusable),
        )
        db.execute(
            """INSERT INTO queue_aggregate_windows VALUES(?,?,?,?) ON CONFLICT(run_id,second) DO
            UPDATE SET length=excluded.length,confidence=excluded.confidence""",
            (run, int(progress.seconds), reading.length, reading.confidence),
        )

    def finish(
        self,
        run: str,
        status: str,
        *,
        events: Sequence[Transition] = (),
        error: str | None = None,
        limit: int = 100_000,
    ) -> None:
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            store_events(db, run, events)
            self._check_events(db, run, limit, events)
            db.execute(
                "UPDATE queue_runs SET status=?,error=?,ended=? WHERE id=? AND status='RUNNING'",
                (status, error, time.time(), run),
            )

    def delete_run(self, run: str, *, owner: str) -> None:
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if owned_run(db, run, owner)["status"] == "RUNNING":
                raise ConflictError("run is active")
            db.execute("DELETE FROM queue_runs WHERE id=?", (run,))

    def purge_expired(self, max_age_seconds: float, *, clear_orphans: bool = False) -> int:
        """Public-demo retention. It only ever removes visitor-owned rows, never the local operator's."""
        cutoff = time.time() - max_age_seconds
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            removed = db.execute(
                "DELETE FROM queue_runs WHERE ended IS NOT NULL AND ended < ? "
                "AND queue_id IN (SELECT id FROM queue_configs WHERE owner != '')",
                (cutoff,),
            ).rowcount
            if clear_orphans:
                db.execute(
                    "DELETE FROM queue_configs WHERE owner != '' AND id NOT IN (SELECT queue_id FROM queue_runs) "
                    "AND owner NOT IN (SELECT owner FROM visitor_sessions WHERE expires > ?)",
                    (time.time(),),
                )
            return int(removed)
