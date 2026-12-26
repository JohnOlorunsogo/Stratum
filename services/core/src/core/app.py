"""The Core API."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from sqlalchemy import text

from core import realtime
from core.identity import api as identity_api
from core.kit import errors, logs, tracing
from core.kit.config import settings
from core.kit.runtime import Runtime
from core.work import api as work_api


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.runtime = await Runtime.start()
    yield
    await app.state.runtime.close()


def create_app() -> FastAPI:
    s = settings()
    logs.configure(s.cell)
    tracing.configure("core", s.otlp_endpoint if s.env != "test" else None)
    app = FastAPI(title="Delivery platform API", version="1", lifespan=_lifespan)
    errors.install(app)
    for module in (identity_api, work_api, realtime):
        app.include_router(module.router)

    @app.middleware("http")
    async def _guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # The session travels in a cookie, so changes must come from our own pages
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin not in (
            None,
            *s.web_origins,
        ):
            return JSONResponse(
                {"type": "urn:problem:wrong_origin", "code": "wrong_origin", "status": 403,
                 "title": "Changes must come from the app"},
                403,
                media_type="application/problem+json",
            )  # fmt: skip
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/health", include_in_schema=False)
    async def _health(request: Request) -> dict[str, str]:
        async with request.app.state.runtime.db.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok"}

    FastAPIInstrumentor.instrument_app(app, excluded_urls="health")
    return app
