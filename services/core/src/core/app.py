"""The Core API."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.routing import APIRoute, iter_route_contexts
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.trace import Span
from sqlalchemy import text
from starlette.types import Scope

from core import realtime
from core.ai import api as ai_api
from core.collaboration import api as collaboration_api
from core.file import api as file_api
from core.identity import api as identity_api
from core.identity.public import needs_session
from core.kit import errors, logs, measures, tracing
from core.kit.config import settings
from core.kit.guard import Guard
from core.kit.runtime import Runtime
from core.notification import api as notification_api
from core.platform import api as platform_api
from core.platform import (
    closing_api,
    dashboard_api,
    exports_api,
    person_api,
    plan_api,
    support_api,
)
from core.time_budget import api as time_api
from core.work import api as work_api


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    measures.serve(settings().metrics_port)
    app.state.runtime = await Runtime.start()
    yield
    await app.state.runtime.close()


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
    if s.env == "production" and not s.sells:
        logs.log.warning("nothing is sold: CORE_STRIPE_KEY is not set, and no trial ends")
    tracing.configure("core", s.otlp_endpoint if s.env != "test" else None)
    # The page about the API in the web app reads it. No pages of others are loaded to show it
    app = FastAPI(
        title="Stratum API", version="1", lifespan=_lifespan,
        openapi_url="/v1/openapi.json", docs_url=None, redoc_url=None,
    )  # fmt: skip
    errors.install(app)
    for module in (
        identity_api, work_api, time_api, collaboration_api, file_api, notification_api,
        platform_api, exports_api, plan_api, support_api, closing_api, person_api,
        dashboard_api, ai_api, realtime,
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
