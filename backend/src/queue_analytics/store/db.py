"""Connections and forward-only migrations.

Each migration is applied in one transaction together with the ``user_version`` bump. A database written by a
newer app is refused rather than "downgraded", so an older build can never overwrite newer data.
"""

import re
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from importlib import resources
from pathlib import Path

_BUSY_TIMEOUT_MS = 5000
_MIGRATION_NAME = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")


class StoreError(RuntimeError):
    """The database cannot be opened or used."""


class SchemaTooNewError(StoreError):
    """The database was written by a newer version of this application."""


def _migrations() -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for entry in resources.files("queue_analytics.store").joinpath("migrations").iterdir():
        match = _MIGRATION_NAME.match(entry.name)
        if match:
            found.append((int(match.group(1)), entry.read_text(encoding="utf-8")))
    return sorted(found)


def latest_version() -> int:
    """The newest schema version this build can read and write."""
    return _migrations()[-1][0]


class Database:
    def __init__(self, path: Path) -> None:
        self._path = path

    @contextmanager
    def connect(self) -> Generator[sqlite3.Connection]:
        """A short-lived connection: committed on success, rolled back on error, always closed."""
        conn = sqlite3.connect(self._path, timeout=_BUSY_TIMEOUT_MS / 1000)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
        except sqlite3.DatabaseError as error:
            conn.close()
            raise StoreError("database file is not a usable SQLite database") from error
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def migrate(self) -> None:
        migrations = _migrations()
        latest = migrations[-1][0]
        try:
            with self.connect() as conn:
                current = int(conn.execute("PRAGMA user_version").fetchone()[0])
                if current > latest:
                    raise SchemaTooNewError(f"database schema {current} is newer than this app supports ({latest})")
                for number, script in migrations:
                    if number > current:
                        self._apply(conn, number, script)
        except sqlite3.DatabaseError as error:
            raise StoreError("database file is corrupt or is not a SQLite database") from error

    @staticmethod
    def _apply(conn: sqlite3.Connection, number: int, script: str) -> None:
        try:
            conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {int(number)};\nCOMMIT;")
        except sqlite3.Error:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
