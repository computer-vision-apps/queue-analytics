"""Server-issued identity for public-demo visitors. A client's IP address, or any ID it sends, is never identity."""

import hashlib
import secrets
import time
import uuid
from dataclasses import dataclass

from queue_analytics.store.visitors import VisitorStore

COOKIE = "qa_visitor"
_MAX_AGE_SECONDS = 86_400.0


@dataclass(frozen=True, slots=True)
class Visit:
    owner: str
    expires: float
    token: str


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Visitors:
    """Sessions that end after `idle_seconds` without a request, and after a day at most."""

    def __init__(self, store: VisitorStore, *, idle_seconds: float, limit: int) -> None:
        self._store, self._idle, self._limit = store, idle_seconds, limit

    def resume(self, token: str) -> Visit | None:
        row = self._store.renew(_digest(token), idle_seconds=self._idle, max_age_seconds=_MAX_AGE_SECONDS)
        if row is None:
            return None
        return Visit(str(row["owner"]), float(row["expires"]), token)

    def start(self) -> Visit | None:
        """A new visitor, or None while the demo already holds as many live visitors as it allows."""
        token, owner = secrets.token_urlsafe(32), uuid.uuid4().hex
        now = time.time()
        added = self._store.add(_digest(token), owner, now=now, expires=now + self._idle, limit=self._limit)
        return Visit(owner, now + self._idle, token) if added else None

    def live(self, owner: str) -> bool:
        """Whether the session is still open, without counting this check as activity."""
        return self._store.live(owner, time.time())
