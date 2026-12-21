"""Visitor sessions and the removal of everything a departed visitor owned."""

import sqlite3
import time

from queue_analytics.store.db import Database

_OWNED = (
    "SELECT owner FROM queue_configs WHERE owner != '' UNION SELECT owner FROM operations WHERE owner != ''"
)


class VisitorStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    def renew(self, token_hash: str, *, idle_seconds: float, max_age_seconds: float) -> sqlite3.Row | None:
        """Verify and extend a live session in one write transaction, using the time after lock acquisition."""
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            row: sqlite3.Row | None = db.execute(
                "UPDATE visitor_sessions SET expires=MIN(created+?, MAX(expires, ?)) "
                "WHERE token_hash=? AND expires>? AND created+?>? RETURNING owner, expires",
                (max_age_seconds, now + idle_seconds, token_hash, now, max_age_seconds, now),
            ).fetchone()
            return row

    def live(self, owner: str, now: float) -> bool:
        with self.db.connect() as db:
            query = "SELECT 1 FROM visitor_sessions WHERE owner=? AND expires>?"
            return db.execute(query, (owner, now)).fetchone() is not None

    def add(self, token_hash: str, owner: str, *, now: float, expires: float, limit: int) -> bool:
        """Store a new session unless `limit` sessions are already live. Live sessions are never evicted."""
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM visitor_sessions WHERE expires<=?", (now,))
            if db.execute("SELECT count(*) FROM visitor_sessions").fetchone()[0] >= limit:
                return False
            db.execute("INSERT INTO visitor_sessions VALUES(?,?,?,?)", (token_hash, owner, now, expires))
        return True

    def departed(self, now: float, *, holding: set[str]) -> set[str]:
        """Owners that still have data (here or in `holding`) but no live session."""
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM visitor_sessions WHERE expires<=?", (now,))
            owners = {str(row[0]) for row in db.execute(_OWNED)} | holding
            live = {str(row[0]) for row in db.execute("SELECT owner FROM visitor_sessions")}
        return owners - live - {""}

    def run_ids(self, owner: str) -> list[str]:
        with self.db.connect() as db:
            rows = db.execute(
                "SELECT r.id FROM queue_runs r JOIN queue_configs q ON q.id=r.queue_id WHERE q.owner=?", (owner,)
            )
            return [str(row[0]) for row in rows]

    def remove(self, owner: str) -> None:
        """Delete a visitor's queues (runs, events and annotations follow by cascade) and replay records."""
        with self.db.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM queue_configs WHERE owner=? AND owner != ''", (owner,))
            db.execute("DELETE FROM operations WHERE owner=? AND owner != ''", (owner,))
