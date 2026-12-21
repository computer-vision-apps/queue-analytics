"""Cookie transport for visitor sessions, and the owner every data route works for."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response

from queue_analytics.api.errors import ApiError
from queue_analytics.api.present import stamp
from queue_analytics.service.runner import Runners
from queue_analytics.service.visitors import COOKIE, Visit

_LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})


def _token(request: Request) -> str | None:
    """The session cookie. Two cookies of this name mean another page planted one, so neither is trusted."""
    pairs = (pair.strip().partition("=") for header in request.headers.getlist("cookie") for pair in header.split(";"))
    values = [value for name, _, value in pairs if name == COOKIE]
    if len(values) > 1:
        raise ApiError(401, "session_required", "send exactly one session cookie")
    return values[0] if values else None


def current_owner(request: Request) -> str:
    """The data owner for this request: the local operator, or the visitor named by a live session cookie."""
    workers: Runners = request.app.state.workers
    if workers.visitors is None:
        return ""
    workers.purge()
    token = _token(request)
    if token is None:
        raise ApiError(401, "session_required", "open a demo session first")
    visit = workers.visitors.resume(token)
    if visit is None:
        raise ApiError(401, "session_expired", "this demo session has ended")
    return visit.owner


Owner = Annotated[str, Depends(current_owner)]


def _remember(request: Request, response: Response, visit: Visit) -> None:
    secure = request.url.scheme == "https" or request.url.hostname not in _LOOPBACK
    response.set_cookie(COOKIE, visit.token, path="/", httponly=True, samesite="strict", secure=secure)


def session_routes(workers: Runners) -> APIRouter:
    router = APIRouter()

    @router.post("/session")
    def open_session(request: Request, response: Response) -> dict[str, Any]:
        if workers.visitors is None:
            return {"visitorId": None, "expiresAt": None}
        workers.purge()
        token = _token(request)
        visit = workers.visitors.resume(token) if token else None
        if visit is None:
            visit = workers.new_visit(request.client.host if request.client is not None else "unknown")
            _remember(request, response, visit)
        return {"visitorId": visit.owner, "expiresAt": stamp(visit.expires)}

    return router
