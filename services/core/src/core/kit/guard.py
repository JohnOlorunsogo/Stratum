"""What stands before every request."""

import time

from starlette.datastructures import Headers, MutableHeaders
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


def _too_large() -> Response:
    return problem_response(413, "too_large", "That is more than can be sent at once")


class Guard:
    """Refuses changes sent from other sites, and sets the headers every reply needs."""

    def __init__(self, app: ASGIApp, origins: frozenset[str]) -> None:
        self._app, self._origins = app, origins
        self._at_work = 0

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
        # Whether Core is alive must always be answered, or a full one is restarted
        if self._at_work >= MOST_AT_ONCE and not scope["path"].startswith("/health"):
            REQUESTS.labels(method_of(scope["method"]), "unknown", outcome(503)).observe(0)
            return await too_busy()(scope, receive, send)
        came, over, answering, status = 0, False, False, 500

        async def counted() -> Message:
            nonlocal came, over
            message = await receive()
            came += len(message.get("body", b""))
            if came > LARGEST:
                over = True
                raise ValueError("too large")
            return message

        began = time.perf_counter()
        self._at_work += 1

        async def with_headers(message: Message) -> None:
            nonlocal answering, status
            if over and not answering:
                return  # Whatever was made of half a request
            if message["type"] == "http.response.start":
                answering, status = True, message["status"]
                headers = MutableHeaders(scope=message)
                headers.setdefault("Cache-Control", "no-store")
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        try:
            try:
                await self._app(scope, counted, with_headers)
            except ValueError:
                if not over:
                    raise
            if over and not answering:
                over = False
                await _too_large()(scope, receive, with_headers)
        finally:
            self._at_work -= 1
            took = time.perf_counter() - began
            # The kind of address, not the address, which can hold what someone searched for
            route = getattr(scope.get("route"), "path", "unknown")
            REQUESTS.labels(method_of(scope["method"]), route, outcome(status)).observe(took)
        if took > SLOW:
            log.warning(
                "slow request",
                extra={"method": scope["method"], "route": route, "ms": round(took * 1000)},
            )
