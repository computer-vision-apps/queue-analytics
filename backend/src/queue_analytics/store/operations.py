"""Replay records for creates that carry an Idempotency-Key, read and written inside the create's own transaction."""

import hashlib
import sqlite3
import time
from dataclasses import dataclass
from typing import Literal

Kind = Literal["queue", "run"]


class ConflictError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Operation:
    """A client's intent: its key, and a digest of what it asked for."""

    key: str
    fingerprint: str

    @classmethod
    def of(cls, key: str | None, request: str) -> "Operation | None":
        return None if key is None else cls(key, hashlib.sha256(request.encode("utf-8")).hexdigest())


def lookup(db: sqlite3.Connection, owner: str, kind: Kind, operation: Operation) -> str | None:
    """The identifier this key already created, or None when the key is new to this owner."""
    row = db.execute(
        "SELECT fingerprint,result FROM operations WHERE owner=? AND kind=? AND key=?", (owner, kind, operation.key)
    ).fetchone()
    if row is None:
        return None
    if row["fingerprint"] != operation.fingerprint:
        raise ConflictError("this Idempotency-Key was already used for a different request")
    return str(row["result"])


def record(db: sqlite3.Connection, owner: str, kind: Kind, operation: Operation, *, result: str) -> None:
    db.execute(
        "INSERT INTO operations(owner,kind,key,fingerprint,result,created) VALUES(?,?,?,?,?,?)",
        (owner, kind, operation.key, operation.fingerprint, result, time.time()),
    )
