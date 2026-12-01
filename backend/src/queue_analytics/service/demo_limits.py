"""Bounded in-memory rate limiting, global upload concurrency, and TTL tracking for public demo mode."""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict, deque

_MAX_TRACKED_CLIENTS = 1024


class DemoLimiter:
    """Tracks per-client sliding-window request rates and bounded concurrent upload decodes."""

    def __init__(
        self,
        *,
        rate_limit_requests: int,
        rate_limit_window_seconds: float,
        max_concurrent_uploads: int,
    ) -> None:
        self._limit = rate_limit_requests
        self._window = rate_limit_window_seconds
        self._max_uploads = max_concurrent_uploads
        self._lock = threading.Lock()
        self._clients: OrderedDict[str, deque[float]] = OrderedDict()
        self._active_uploads = 0
        self._last_purge = 0.0

    def check_rate(self, client_key: str) -> int | None:
        """Record a heavy request for `client_key`; return Retry-After seconds if rate-limited."""
        now = time.monotonic()
        cutoff = now - self._window
        with self._lock:
            bucket = self._clients.get(client_key)
            if bucket is None:
                while len(self._clients) >= _MAX_TRACKED_CLIENTS:
                    self._clients.popitem(last=False)
                bucket = deque()
                self._clients[client_key] = bucket
            else:
                self._clients.move_to_end(client_key)
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._limit:
                return max(1, math.ceil(self._window - (now - bucket[0])))
            bucket.append(now)
            return None

    def acquire_upload(self, client_key: str) -> int | None:
        """Reserve a concurrent upload decode slot after checking client rate limit. Returns Retry-After on reject."""
        retry = self.check_rate(client_key)
        if retry is not None:
            return retry
        with self._lock:
            if self._active_uploads >= self._max_uploads:
                return 2
            self._active_uploads += 1
            return None

    def release_upload(self) -> None:
        with self._lock:
            if self._active_uploads > 0:
                self._active_uploads -= 1

    def should_purge(self, interval_seconds: float = 15.0) -> bool:
        now = time.monotonic()
        with self._lock:
            if now - self._last_purge < interval_seconds:
                return False
            self._last_purge = now
            return True
