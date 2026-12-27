"""The cookies. Page scripts can read none of them."""

import hashlib
import secrets
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request, Response

from core.identity import sessions
from core.identity.public import access_cookie, access_of
from core.identity.sessions import Method, SignedIn, Tokens
from core.kit.config import settings
from core.kit.db import Tx
from core.kit.errors import Problem
from core.kit.keys import ACCESS_LENGTH
from core.kit.runtime import Run

REFRESH_PATH = "/v1/auth/refresh"
_AUTH = "/v1/auth"
_YEAR = 400 * 24 * 3600


def _name(base: str) -> str:
    return f"__Secure-{base}" if settings().secure_cookies else base


def _tie() -> str:
    return "__Host-tie" if settings().secure_cookies else "tie"


class Browser:
    def __init__(self, request: Request, response: Response, run: Run) -> None:
        self._cookies, self._response, self._run = request.cookies, response, run
        self._access = access_of(request)

    @property
    def refresh_token(self) -> str | None:
        return self._cookies.get(_name("refresh"))

    @property
    def device(self) -> str | None:
        return self._cookies.get(_name("device"))

    def _set(
        self, name: str, value: str, *, path: str, age: int, strict: bool, to: Response | None
    ) -> None:
        (to or self._response).set_cookie(
            name, value, max_age=age, path=path, httponly=True,
            secure=settings().secure_cookies, samesite="strict" if strict else "lax",
        )  # fmt: skip

    def keep(self, tokens: Tokens, to: Response | None = None) -> None:
        self._set(
            access_cookie(), tokens.access, path="/", strict=False, to=to,
            age=int(ACCESS_LENGTH.total_seconds()),
        )  # fmt: skip
        # Sent to one address only, so it is exposed as rarely as possible
        self._set(
            _name("refresh"), tokens.refresh, path=REFRESH_PATH, strict=True, to=to,
            age=int(sessions.LONGEST.total_seconds()),
        )  # fmt: skip
        if tokens.device:
            self._set(_name("device"), tokens.device, path=_AUTH, age=_YEAR, strict=False, to=to)

    def clear(self) -> None:
        secure = settings().secure_cookies
        self._response.delete_cookie(access_cookie(), path="/", secure=secure, httponly=True)
        self._response.delete_cookie(
            _name("refresh"), path=REFRESH_PATH, secure=secure, httponly=True, samesite="strict"
        )

    # --- tying a sign-in to the browser that began it -----------------------

    def tie(self) -> str:
        """Returns a hash to store. Only this browser can later show the value behind it."""
        value = secrets.token_urlsafe(32)
        # Only this exact host can set a __Host- cookie, not a neighbour under the same domain
        self._set(_tie(), value, path="/", age=24 * 3600, strict=False, to=None)
        return hashlib.sha256(value.encode()).hexdigest()

    def tied(self, stored: str) -> bool:
        value = self._cookies.get(_tie(), "")
        return secrets.compare_digest(hashlib.sha256(value.encode()).hexdigest(), stored)

    # --- finishing a sign-in ------------------------------------------------

    async def current(self) -> SignedIn | None:
        return await sessions.who(self._run.db, self._access) if self._access else None

    async def sign_in(
        self, tx: Tx, user_id: UUID, methods: list[Method], *, strong: bool,
        before: SignedIn | None, confirm: bool, to: Response | None = None,
        only_in: UUID | None = None,
    ) -> None:  # fmt: skip
        """`tx` may be outside any person; from here it acts as this one. `before` is whoever
        was signed in, read before the transaction began. `only_in`: this organization's own
        system said who it is, which opens nothing else."""
        await sessions.act_as(tx, user_id)
        if confirm:
            if before is None or before.user.id != user_id:
                raise Problem(403, "other_person", "That belongs to a different account")
            await sessions.confirm(tx, before.session_id, methods, strong=strong)
            return
        if before is not None:
            await sessions.act_as(tx, before.user.id)
            await sessions.end_in(tx, before.user.id, before.session_id, "sign_out")
            await sessions.act_as(tx, user_id)
        self.keep(
            await sessions.start(
                tx,
                user_id,
                methods,
                strong=strong,
                device=self.device,
                own=only_in is None,
                through=sessions.now_through(only_in) if only_in else None,
            ),
            to,
        )


Here = Annotated[Browser, Depends()]
__all__ = ["REFRESH_PATH", "Browser", "Here"]
