"""API conventions: versions, cursor paging and safe repeats."""

import base64
import binascii
import hashlib
import json
from collections.abc import Awaitable, Callable, Sequence
from typing import Annotated, Any
from uuid import UUID

from fastapi import Header, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from core.kit.db import Tx
from core.kit.errors import Problem


class Body(BaseModel):
    """Request bodies refuse unknown fields, so a misspelt field is an error, not a no-op."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None


# --- versions ---------------------------------------------------------------


def etag(version: int) -> str:
    return f'"{version}"'


def _if_match(if_match: Annotated[str | None, Header()] = None) -> int:
    if if_match is None:
        raise Problem(428, "version_required", "Send If-Match with the version you are changing")
    value = if_match.removeprefix("W/").strip('"')
    if not value.isascii() or not value.isdigit() or len(value) > 18:
        raise Problem(400, "invalid_version", "If-Match must hold one version number")
    return int(value)


if_match = _if_match


def conflict(current: BaseModel, version: int) -> Problem:
    return Problem(
        412,
        "version_conflict",
        "Someone else changed this first",
        headers={"ETag": etag(version)},
        current=current,
    )


# --- paging -----------------------------------------------------------------

Limit = Annotated[int, Query(ge=1, le=200)]


def encode_cursor(*keys: Any) -> str:
    raw = json.dumps(jsonable_encoder(keys), separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str, kinds: Sequence[Callable[[Any], Any]]) -> list[Any]:
    try:
        raw = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        if not isinstance(raw, list):
            raise ValueError
        return [kind(x) for kind, x in zip(kinds, raw, strict=True)]
    except (ValueError, TypeError, AttributeError, OverflowError, binascii.Error) as e:
        raise Problem(400, "invalid_cursor", "The cursor is not valid") from e


# --- safe repeats -----------------------------------------------------------


class Idempotency:
    """Give a POST the same answer when it is sent again with the same key within 24 hours.

    The key is claimed in the same transaction as the change. A repeat that arrives while the
    first is running waits on the claim, then reads the finished answer.
    """

    def __init__(
        self,
        request: Request,
        response: Response,
        idempotency_key: Annotated[str | None, Header(min_length=8, max_length=200)] = None,
    ) -> None:
        self._request, self._response, self._key = request, response, idempotency_key

    async def run[T: BaseModel](
        self, tx: Tx, body: BaseModel, kind: type[T], action: Callable[[], Awaitable[T]]
    ) -> T:
        if self._key is None:
            return await action()
        assert tx.user_id is not None  # noqa: S101
        digest = hashlib.sha256(
            f"{self._request.method} {self._request.url.path}\n{body.model_dump_json()}".encode()
        ).hexdigest()
        params: dict[str, UUID | str] = {"user": tx.user_id, "key": self._key}
        claimed = await tx.conn.scalar(
            text(
                "INSERT INTO kit.idempotency (user_id, key, request_hash)"
                " VALUES (:user, :key, :hash)"
                " ON CONFLICT (user_id, key) DO UPDATE"
                "   SET request_hash = excluded.request_hash, response = NULL, created_at = now()"
                "   WHERE kit.idempotency.created_at < now() - interval '24 hours'"
                " RETURNING true"
            ),
            {**params, "hash": digest},
        )
        if not claimed:
            row = (
                await tx.conn.execute(
                    text(
                        "SELECT request_hash, response FROM kit.idempotency"
                        " WHERE user_id = :user AND key = :key"
                    ),
                    params,
                )
            ).one()
            if row.request_hash != digest:
                raise Problem(
                    422, "idempotency_key_reused", "This key was used for a different request"
                )
            self._response.headers["Idempotent-Replay"] = "true"
            return kind.model_validate(row.response)
        result = await action()
        await tx.conn.execute(
            text(
                "UPDATE kit.idempotency SET response = CAST(:response AS jsonb)"
                " WHERE user_id = :user AND key = :key"
            ),
            {**params, "response": result.model_dump_json()},
        )
        return result
