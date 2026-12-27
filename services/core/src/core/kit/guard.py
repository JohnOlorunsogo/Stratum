"""What stands before every request."""

import time

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from core.kit.caller import Caller, current_caller
from core.kit.errors import problem_response
from core.kit.logs import log

# Far beyond what anyone should wait. Whoever looks into a complaint starts here
SLOW = 2.0


class Guard:
    """Refuses changes sent from other sites, and sets the headers every reply needs."""

    def __init__(self, app: ASGIApp, origins: frozenset[str]) -> None:
        self._app, self._origins = app, origins

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self._app(scope, receive, send)
        sent = Headers(scope=scope)
        client = scope.get("client")
        current_caller.set(Caller(client[0] if client else None, sent.get("user-agent")))
        # The session travels in a cookie, so changes must come from our own pages
        origin = sent.get("origin")
        if (
            scope["method"] not in ("GET", "HEAD", "OPTIONS")
            and origin is not None
            and origin not in self._origins
        ):
            refusal = problem_response(403, "wrong_origin", "Changes must come from the app")
            return await refusal(scope, receive, send)

        began = time.perf_counter()

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("Cache-Control", "no-store")
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        await self._app(scope, receive, with_headers)
        took = time.perf_counter() - began
        if took > SLOW:
            # The kind of address, not the address, which can hold what someone searched for
            route = getattr(scope.get("route"), "path", "unknown")
            log.warning(
                "slow request",
                extra={"method": scope["method"], "route": route, "ms": round(took * 1000)},
            )
