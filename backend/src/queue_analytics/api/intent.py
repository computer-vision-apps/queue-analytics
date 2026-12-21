"""The Idempotency-Key header: a client's name for one create it may have to send again."""

import re
from typing import Annotated

from fastapi import Header, Response

from queue_analytics.api.errors import ApiError
from queue_analytics.store.operations import Operation

_KEY = re.compile(r"^[A-Za-z0-9._:-]{8,80}$")

IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]


def intent(key: str | None, request: str) -> Operation | None:
    if key is not None and _KEY.fullmatch(key) is None:
        raise ApiError(400, "invalid_idempotency_key", "Idempotency-Key must be 8 to 80 letters, digits or . _ : -")
    return Operation.of(key, request)


def mark_replay(response: Response, replayed: bool) -> None:
    if replayed:
        response.headers["Idempotency-Replayed"] = "true"
