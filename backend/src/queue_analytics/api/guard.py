"""Loopback request guard (pure ASGI, so streaming responses are untouched).

Because the app binds to loopback and has no login, the protection against a hostile web page in the user's
browser is: an allowlisted Host header (DNS rebinding), Origin and Fetch-Metadata checks (CSRF), JSON-only
writes, a hard body bound, and security headers on every response.
"""

import logging
import re
import uuid
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any, NamedTuple
from urllib.parse import urlparse

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

log = logging.getLogger("queue_analytics.guard")

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
App = Callable[[Scope, Receive, Send], Awaitable[None]]

_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_SAME_SITE = frozenset({"same-origin", "none"})
MAX_BODY_BYTES = 65_536
_MAX_HOST_LEN = 253
_CSP = (
    "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self'; "
    "script-src 'self'; connect-src 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
)
_UPLOAD_TYPES = ("video/mp4", "video/webm", "application/octet-stream")
_SECURITY_HEADERS = {
    "content-security-policy": _CSP,
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "cross-origin-resource-policy": "same-origin",
    "permissions-policy": "camera=(), microphone=(), geolocation=()",
}


class Problem(NamedTuple):
    status: int
    code: str
    message: str


_TOO_LARGE = Problem(413, "payload_too_large", "request body is too large")
_INTERNAL = Problem(500, "internal_error", "something went wrong; quote the correlation ID")


class _TooLargeError(Exception):
    """Raised from the wrapped receive when a streamed body passes the bound."""


def _content_length(headers: Headers) -> int | None:
    raw = headers.get("content-length")
    if raw is None:
        return 0
    return int(raw) if raw.isascii() and raw.isdigit() else None


async def _reject(problem: Problem, cid: str, *, scope: Scope, receive: Receive, send: Send) -> None:
    body = {"error": {"code": problem.code, "message": problem.message, "correlationId": cid}}
    await JSONResponse(body, status_code=problem.status)(scope, receive, send)


class _Responder:
    """Adds the security headers and correlation ID to whichever response is sent, and remembers if it started."""

    def __init__(self, send: Send, cid: str, *, no_store: bool) -> None:
        self._send = send
        self._extra = {**_SECURITY_HEADERS, "x-correlation-id": cid}
        if no_store:
            self._extra["cache-control"] = "no-store"
        self.started = False

    async def send(self, message: Message) -> None:
        if message["type"] == "http.response.start":
            self.started = True
            out = list(message.get("headers", []))
            present = {name.decode().lower() for name, _ in out}
            out += [(k.encode(), v.encode()) for k, v in self._extra.items() if k not in present]
            message = {**message, "headers": out}
        await self._send(message)


def _bounded(receive: Receive, limit: int) -> Receive:
    received = 0

    async def limited() -> Message:
        nonlocal received
        message = await receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b""))
            if received > limit:
                raise _TooLargeError
        return message

    return limited


class GuardMiddleware:
    def __init__(
        self,
        app: App,
        *,
        allowed_hosts: frozenset[str],
        allowed_origins: frozenset[str],
        max_body: int = MAX_BODY_BYTES,
        max_upload_bytes: int = MAX_BODY_BYTES,
        demo_mode: bool = False,
    ) -> None:
        self._app, self._hosts, self._origins = app, allowed_hosts, allowed_origins
        self._max, self._max_upload, self._demo_mode = max_body, max_upload_bytes, demo_mode

    def _body_limit(self, scope: Scope) -> int:
        if scope["method"] == "POST" and scope["path"] == "/api/v1/uploads":
            return self._max_upload
        return self._max

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        raw = headers.get("x-correlation-id", "")
        cid = raw if _SAFE_ID.match(raw) else uuid.uuid4().hex
        scope.setdefault("state", {})["correlation_id"] = cid
        responder = _Responder(send, cid, no_store=scope["path"].startswith(("/api", "/health")))
        problem = self._check(scope, headers)
        if problem is not None:
            await _reject(problem, cid, scope=scope, receive=receive, send=responder.send)
            return
        try:
            await self._app(scope, _bounded(receive, self._body_limit(scope)), responder.send)
        except _TooLargeError:
            if not responder.started:
                await _reject(_TOO_LARGE, cid, scope=scope, receive=receive, send=responder.send)
        except Exception:
            # Handled here, inside the guard, so the 500 also carries the security headers and correlation ID
            # (Starlette's outermost error layer would send it without them). Only the exception type is logged.
            log.exception("unhandled error", extra={"correlationId": cid, "path": scope["path"]})
            if responder.started:
                raise
            await _reject(_INTERNAL, cid, scope=scope, receive=receive, send=responder.send)

    def _check(self, scope: Scope, headers: Headers) -> Problem | None:
        for check in (self._check_host, self._check_origin, self._check_body):
            problem = check(scope, headers)
            if problem is not None:
                return problem
        return None

    def _check_host(self, _scope: Scope, headers: Headers) -> Problem | None:
        host = headers.get("host", "").lower()
        if host in self._hosts:
            return None
        if self._demo_mode and "*" in self._hosts and 0 < len(host) <= _MAX_HOST_LEN and not any(
            c.isspace() for c in host
        ):
            return None
        return Problem(403, "host_not_allowed", "this host name is not allowed")

    def _same_demo_origin(self, origin: str, host: str) -> bool:
        return bool(self._demo_mode and host and urlparse(origin).netloc.lower() == host)

    def _check_origin(self, scope: Scope, headers: Headers) -> Problem | None:
        site, origin = headers.get("sec-fetch-site"), headers.get("origin")
        host = headers.get("host", "").lower()
        foreign_origin = origin is not None and origin not in self._origins and not self._same_demo_origin(origin, host)
        if scope["method"] in _UNSAFE:
            if foreign_origin:
                return Problem(403, "origin_not_allowed", "cross-origin requests are not allowed")
            if origin is None and site is not None and site not in _SAME_SITE:
                return Problem(403, "origin_not_allowed", "cross-site requests are not allowed")
        elif scope["path"].startswith("/api") and (site == "cross-site" or foreign_origin):
            return Problem(403, "cross_site_blocked", "cross-site reads are not allowed")
        return None

    def _check_body(self, scope: Scope, headers: Headers) -> Problem | None:
        length = _content_length(headers)
        if length is None:
            return Problem(400, "invalid_content_length", "Content-Length must be a number")
        has_body = length > 0 or "transfer-encoding" in headers
        content_type = headers.get("content-type", "").lower()
        if scope["method"] == "POST" and scope["path"] == "/api/v1/uploads":
            wrong_upload = not content_type.startswith(_UPLOAD_TYPES)
            if has_body and wrong_upload:
                return Problem(415, "unsupported_media_type", "send an mp4 or webm video stream")
            return _TOO_LARGE if length > self._max_upload else None
        wrong_type = not content_type.startswith("application/json")
        if scope["method"] in _UNSAFE and has_body and wrong_type:
            return Problem(415, "unsupported_media_type", "send application/json")
        return _TOO_LARGE if length > self._max else None
