"""Verified backup and restore of the SQLite database.

A backup uses SQLite's online backup API, so it is a consistent snapshot even while the app is writing. Nothing is
trusted until it has been opened and checked: ``integrity_check``, ``foreign_key_check``, the expected tables and a
schema version no newer than this build understands. Files are written beside their destination and renamed into
place, so an interrupted run never leaves a half-written database where a good one used to be.

Restore needs the app to be stopped. It refuses a target that still has unmerged write-ahead-log data. Whenever a file
is replaced (``--overwrite``), the old one is kept next to it as ``<name>.previous`` so the step can be undone. Restore
does not migrate: an older backup is brought forward by the app the next time it starts.
"""

import argparse
import contextlib
import json
import os
import re
import sqlite3
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from queue_analytics.store.db import SchemaTooNewError, StoreError, latest_version

REQUIRED_TABLES = frozenset(
    {
        "queue_configs",
        "queue_runs",
        "queue_transitions",
        "queue_aggregate_windows",
        "processing_health",
        "evaluation_annotations",
    }
)
_TABLE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_BUSY_SECONDS = 5.0
_KEPT_SUFFIX = ".previous"


class BackupError(StoreError):
    """A backup or restore was refused or failed; nothing was changed."""


@dataclass(frozen=True)
class BackupReport:
    """What a verified database file contains. Only the file name is recorded, never its directory."""

    file: str
    schema_version: int
    size_bytes: int
    rows: dict[str, int]


def _read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=_BUSY_SECONDS)


def _row_counts(conn: sqlite3.Connection) -> dict[str, int]:
    listing = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
    names = [str(r[0]) for r in listing]
    counts: dict[str, int] = {}
    for name in sorted(names):
        if not _TABLE_NAME.match(name):  # the name comes from the file being checked, so it is not trusted
            raise BackupError("the file contains a table with an unexpected name")
        query = f'SELECT count(*) FROM "{name}"'  # ruff: ignore[hardcoded-sql-expression] - name matched a strict pattern
        counts[name] = int(conn.execute(query).fetchone()[0])
    return counts


def _check(conn: sqlite3.Connection) -> tuple[int, dict[str, int]]:
    problems = [str(r[0]) for r in conn.execute("PRAGMA integrity_check")]
    if problems != ["ok"]:
        raise BackupError(f"integrity check failed: {problems[0]}")
    orphans = conn.execute("PRAGMA foreign_key_check").fetchall()
    if orphans:
        raise BackupError(f"{len(orphans)} rows refer to rows that do not exist")
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if version > latest_version():
        raise SchemaTooNewError(f"schema {version} is newer than this app supports ({latest_version()})")
    rows = _row_counts(conn)
    if version < 1 or not rows.keys() >= REQUIRED_TABLES:
        raise BackupError("the file is not a database written by this application")
    return version, rows


def verify(path: Path) -> BackupReport:
    """Open a database read-only and prove it is whole. Raises ``BackupError`` and never modifies the file."""
    if not path.is_file():
        raise BackupError("the file was not found")
    try:
        with contextlib.closing(_read_only(path)) as conn:
            version, rows = _check(conn)
    except sqlite3.DatabaseError as error:
        raise BackupError("the file is not a usable SQLite database") from error
    return BackupReport(file=path.name, schema_version=version, size_bytes=path.stat().st_size, rows=rows)


def _temp_beside(destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent)
    os.close(handle)
    return Path(name)


def _snapshot(source: Path, temp: Path) -> None:
    """Copy ``source`` into ``temp`` as one self-contained file (no write-ahead log to carry along)."""
    try:
        with (
            contextlib.closing(sqlite3.connect(source, timeout=_BUSY_SECONDS)) as src,
            contextlib.closing(sqlite3.connect(temp)) as dst,
        ):
            src.backup(dst)
            dst.execute("PRAGMA journal_mode = DELETE")
    except sqlite3.DatabaseError as error:
        raise BackupError("the database could not be copied") from error


def _flush(path: Path) -> None:
    with path.open("rb+") as handle:
        os.fsync(handle.fileno())


def _discard(path: Path) -> None:
    with contextlib.suppress(OSError):
        path.unlink()


def _produce(source: Path, destination: Path, *, overwrite: bool) -> BackupReport:
    """Snapshot, verify, then rename into place. The caller has already checked the source."""
    if destination.exists() and not overwrite:
        raise BackupError("the destination already exists (use --overwrite to replace it)")
    temp: Path | None = None
    try:
        temp = _temp_beside(destination)
        _snapshot(source, temp)
        report = verify(temp)
        _flush(temp)
        _keep_previous(destination)
        os.replace(temp, destination)
        _clear_sidecars(destination)
        size = destination.stat().st_size
    except OSError as error:
        raise BackupError("the file could not be written into place") from error
    finally:
        if temp is not None:
            _discard(temp)  # a no-op once the file has been renamed into place
    return BackupReport(file=destination.name, schema_version=report.schema_version, size_bytes=size, rows=report.rows)


def _keep_previous(destination: Path) -> None:
    """An existing file is moved aside, not deleted, so replacing it can be undone."""
    if destination.exists():
        os.replace(destination, destination.with_name(destination.name + _KEPT_SUFFIX))


def _clear_sidecars(database: Path) -> None:
    """Leftover empty log/shared-memory files of the replaced database must not be paired with the new file."""
    for suffix in ("-wal", "-shm"):
        _discard(database.with_name(database.name + suffix))


def backup(database: Path, destination: Path, *, overwrite: bool = False) -> BackupReport:
    """Write a verified, consistent copy of ``database``. Safe to run while the app is writing."""
    if not database.is_file():
        raise BackupError("the database was not found")
    if database.resolve() == destination.resolve():
        raise BackupError("the destination is the database itself")
    return _produce(database, destination, overwrite=overwrite)


def _refuse_unmerged_log(target: Path) -> None:
    log = target.with_name(target.name + "-wal")
    if log.exists() and log.stat().st_size > 0:
        raise BackupError("the target has unmerged write-ahead-log data; stop the app so it can finish writing")


def restore(backup_file: Path, target: Path, *, overwrite: bool = False) -> BackupReport:
    """Put a verified backup in place of ``target``. The backup is checked first and left untouched."""
    verify(backup_file)
    if backup_file.resolve() == target.resolve():
        raise BackupError("the target is the backup itself")
    _refuse_unmerged_log(target)
    return _produce(backup_file, target, overwrite=overwrite)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m queue_analytics.store.backup", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("backup", help="write a verified copy of the database")
    make.add_argument("--db", type=Path, required=True)
    make.add_argument("--to", type=Path, required=True)
    make.add_argument("--overwrite", action="store_true")
    back = commands.add_parser("restore", help="replace the database with a verified backup (stop the app first)")
    back.add_argument("--from", dest="source", type=Path, required=True)
    back.add_argument("--db", type=Path, required=True)
    back.add_argument("--overwrite", action="store_true")
    check = commands.add_parser("verify", help="check a database or backup file without changing it")
    check.add_argument("file", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if args.command == "backup":
            report = backup(args.db, args.to, overwrite=args.overwrite)
        elif args.command == "restore":
            report = restore(args.source, args.db, overwrite=args.overwrite)
        else:
            report = verify(args.file)
    except StoreError as error:
        sys.stderr.write(f"refused: {error}\n")
        return 1
    sys.stdout.write(json.dumps(asdict(report), indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
