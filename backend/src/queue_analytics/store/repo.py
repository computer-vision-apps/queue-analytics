"""SQLite ownership of queue snapshots, atomic frames and run lifecycle."""

import hashlib
import sqlite3
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from queue_analytics.domain.engine import Reading, Transition
from queue_analytics.store.db import Database


class NotFoundError(ValueError):
    pass


class ConflictError(ValueError):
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

    def queue(self, queue: str) -> sqlite3.Row:
        with self.db.connect() as db:
            return found(db.execute("SELECT * FROM queue_configs WHERE id=?", (queue,)).fetchone())

    def list_queues(self, limit: int, offset: int) -> list[sqlite3.Row]:
        with self.db.connect() as db:
            return db.execute("SELECT * FROM queue_configs ORDER BY rowid LIMIT ? OFFSET ?", (limit, offset)).fetchall()

    def create_queue(self, payload: str, limit: int) -> str:
        queue = uuid.uuid4().hex
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT count(*) FROM queue_configs").fetchone()[0] >= limit:
                raise LimitError("queue capacity reached")
            db.execute("INSERT INTO queue_configs VALUES(?,1,?)", (queue, payload))
        return queue

    def update_queue(self, queue: str, version: int, payload: str) -> None:
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = found(db.execute("SELECT version FROM queue_configs WHERE id=?", (queue,)).fetchone())
            if current["version"] != version:
                raise VersionConflict("queue configuration changed")
            db.execute("UPDATE queue_configs SET version=version+1,payload=? WHERE id=?", (payload, queue))

    def delete_queue(self, queue: str) -> None:
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            found(db.execute("SELECT id FROM queue_configs WHERE id=?", (queue,)).fetchone())
            if db.execute("SELECT 1 FROM queue_runs WHERE queue_id=? AND status='RUNNING'", (queue,)).fetchone():
                raise ConflictError("queue has an active run")
            db.execute("DELETE FROM queue_configs WHERE id=?", (queue,))

    def run(self, run: str) -> sqlite3.Row:
        with self.db.connect() as db:
            return found(db.execute("SELECT * FROM queue_runs WHERE id=?", (run,)).fetchone())

    def list_runs(self, limit: int, offset: int) -> list[sqlite3.Row]:
        with self.db.connect() as db:
            return db.execute(
                "SELECT * FROM queue_runs ORDER BY created DESC LIMIT ? OFFSET ?", (limit, offset)
            ).fetchall()

    def create_run(self, queue: sqlite3.Row, clip_hash: str, speed: float, *, limit: int) -> str:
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
        return run

    def resume(self, run: str) -> None:
        with self.db.connect() as db:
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

    def delete_run(self, run: str) -> None:
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = found(db.execute("SELECT status FROM queue_runs WHERE id=?", (run,)).fetchone())
            if row["status"] == "RUNNING":
                raise ConflictError("run is active")
            db.execute("DELETE FROM queue_runs WHERE id=?", (run,))

    def purge_expired(self, max_age_seconds: float, *, clear_orphans: bool = False) -> int:
        cutoff = time.time() - max_age_seconds
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            removed = db.execute("DELETE FROM queue_runs WHERE ended IS NOT NULL AND ended < ?", (cutoff,)).rowcount
            if clear_orphans:
                db.execute("DELETE FROM queue_configs WHERE id NOT IN (SELECT DISTINCT queue_id FROM queue_runs)")
            return int(removed)
