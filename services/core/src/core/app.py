"""The Core API."""

import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.routing import APIRoute, iter_route_contexts
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.trace import Span
from sqlalchemy import text
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from core import realtime
from core.collaboration import api as collaboration_api
from core.file import api as file_api
from core.identity import api as identity_api
from core.identity.public import needs_session
from core.kit import errors, logs, tracing
from core.kit.caller import Caller, current_caller
from core.kit.config import settings
from core.kit.errors import problem_response
from core.kit.logs import log
from core.kit.runtime import Runtime
from core.notification import api as notification_api
from core.platform import api as platform_api
from core.platform import exports_api, plan_api
from core.time_budget import api as time_api
from core.work import api as work_api


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.runtime = await Runtime.start()
    yield
    await app.state.runtime.close()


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


def _without_codes(span: Span, scope: Scope) -> None:
    """Google and Microsoft put a sign-in code in the address. It must not be kept in traces."""
    if span.is_recording() and scope["path"].startswith("/v1/auth/callback/"):
        for name in ("http.url", "http.target", "url.full", "url.query"):
            if name in (getattr(span, "attributes", None) or {}):
                span.set_attribute(name, scope["path"])


def _describe_keys(app: FastAPI) -> None:
    """Says in the API description how a program signs in, and where only a person can."""
    write = app.openapi

    def described() -> dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema
        found = write()
        found.setdefault("components", {})["securitySchemes"] = {
            "key": {"type": "http", "scheme": "bearer", "description": "An API key"}
        }
        for route in iter_route_contexts(app.routes):
            of = route.original_route
            if not isinstance(of, APIRoute) or not of.include_in_schema:
                continue
            open_to_keys = "/orgs/{org_id}" in (route.path or "") and not needs_session(of)
            for method in route.methods or ():
                about = found["paths"][route.path][method.lower()]
                if open_to_keys:
                    about["security"] = [{"key": []}]
                else:
                    about["x-person-only"] = True
        return found

    app.openapi = described  # type: ignore[method-assign]


def create_app() -> FastAPI:
    s = settings()
    if s.env in ("staging", "production") and not os.environ.get("FORWARDED_ALLOW_IPS"):
        # Without it every visitor seems to come from the proxy, and they share one set of limits
        raise RuntimeError("FORWARDED_ALLOW_IPS must name the proxy in front of Core")
    logs.configure(s.cell)
    tracing.configure("core", s.otlp_endpoint if s.env != "test" else None)
    # The page about the API in the web app reads it. No pages of others are loaded to show it
    app = FastAPI(
        title="Stratum API", version="1", lifespan=_lifespan,
        openapi_url="/v1/openapi.json", docs_url=None, redoc_url=None,
    )  # fmt: skip
    errors.install(app)
    for module in (
        identity_api, work_api, time_api, collaboration_api, file_api, notification_api,
        platform_api, exports_api, plan_api,
        realtime,
    ):  # fmt: skip
        app.include_router(module.router)

    _describe_keys(app)
    app.add_middleware(Guard, origins=frozenset(s.web_origins))

    @app.get("/health", include_in_schema=False)
    async def _health(request: Request) -> dict[str, str]:
        async with request.app.state.runtime.db.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok"}

    FastAPIInstrumentor.instrument_app(
        app, excluded_urls="health", server_request_hook=_without_codes
    )
    return app
