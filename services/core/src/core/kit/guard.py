"""What stands before every request."""

import asyncio
import time
from collections import Counter

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import ClientDisconnect
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from core.kit.caller import Caller, current_caller
from core.kit.errors import problem_response, too_busy
from core.kit.logs import log
from core.kit.measures import REQUESTS, method_of, outcome

# Far beyond what anyone should wait. Whoever looks into a complaint starts here
SLOW = 2.0
# Files go straight to the storage. The largest that comes here is a list of tasks to import
LARGEST = 20 * 2**20
# Each request at work needs one of 20 database connections now and then. With many more than that,
# all of them only wait for each other. Better to answer most in time and ask the rest to come again
MOST_AT_ONCE = 40
# An office behind one address has many people, but no address may take every place
MOST_OF_ONE_NETWORK = 25
# Seconds. Enough for the largest over a slow line
LONGEST_SENDING = 60


def _too_large() -> Response:
    return problem_response(413, "too_large", "That is more than can be sent at once")


async def _whole(receive: Receive) -> bytes | None:
    """None when it is too large, whatever its headers said."""
    parts, came = [], 0
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            raise ClientDisconnect
        parts.append(message.get("body", b""))
        came += len(parts[-1])
        if came > LARGEST:
            return None
        if not message.get("more_body", False):
            return b"".join(parts)


class Guard:
    """Refuses changes sent from other sites, and sets the headers every reply needs."""

    def __init__(self, app: ASGIApp, origins: frozenset[str]) -> None:
        self._app, self._origins = app, origins
        self._at_work = 0
        self._of: Counter[str] = Counter()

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

        said = sent.get("content-length", "0")
        if not said.isdigit() or int(said) > LARGEST:
            return await _too_large()(scope, receive, send)
        # The whole request first. A slow or silent sender holds no place, and nobody has to be
        # signed in to be one
        try:
            async with asyncio.timeout(LONGEST_SENDING):
                body = await _whole(receive)
        except TimeoutError:
            refusal = problem_response(408, "too_slow", "The request did not arrive in time")
            return await refusal(scope, receive, send)
        except ClientDisconnect:
            return None
        if body is None:
            return await _too_large()(scope, receive, send)

        # Whether Core is alive must always be answered, or a full one is restarted. And Realtime,
        # which asks for ten screens at most at once, ends them all when it hears nothing
        always = scope["path"].startswith(("/health", "/internal/"))
        who = current_caller.get().network
        if not always and (self._at_work >= MOST_AT_ONCE or self._of[who] >= MOST_OF_ONE_NETWORK):
            REQUESTS.labels(method_of(scope["method"]), "unknown", outcome(503)).observe(0)
            return await too_busy()(scope, receive, send)
        status, given = 500, False

        async def again() -> Message:
            nonlocal given
            if given:
                return await receive()  # Only that they have left
            given = True
            return {"type": "http.request", "body": body, "more_body": False}

        began = time.perf_counter()
        if not always:
            self._at_work += 1
            self._of[who] += 1

        async def with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers.setdefault("Cache-Control", "no-store")
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        try:
            await self._app(scope, again, with_headers)
        finally:
            if not always:
                self._at_work -= 1
                self._of[who] -= 1
                if not self._of[who]:
                    del self._of[who]
            took = time.perf_counter() - began
            # The kind of address, not the address, which can hold what someone searched for
            route = getattr(scope.get("route"), "path", "unknown")
            REQUESTS.labels(method_of(scope["method"]), route, outcome(status)).observe(took)
        if took > SLOW:
            log.warning(
                "slow request",
                extra={"method": scope["method"], "route": route, "ms": round(took * 1000)},
            )
