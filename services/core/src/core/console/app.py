"""The console's own server. Run it where only operators can reach it:

    uvicorn --factory core.console.app:create_app --port 58002

It serves its screens too, once they are built and CORE_CONSOLE_FILES names their folder.
"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from core.console import ai, health, organizations, staff
from core.console.store import Store
from core.kit import errors, logs, tracing
from core.kit.config import settings
from core.kit.guard import Guard
from core.kit.runtime import Runtime


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.runtime, app.state.store = await Runtime.start(), Store()
    yield
    await app.state.store.close()
    await app.state.runtime.close()


_HEADERS = (
    (
        b"content-security-policy",
        b"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline';"
        b" frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    ),
    (b"referrer-policy", b"no-referrer"),
    (b"x-robots-tag", b"noindex"),
)


class Closed:
    """What every reply of the console says, its pages too."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", ()), *_HEADERS]
            await send(message)

        await self._app(scope, receive, with_headers)


def create_app() -> FastAPI:
    s = settings()
    if s.env in ("staging", "production"):
        if not os.environ.get("FORWARDED_ALLOW_IPS"):
            raise RuntimeError("FORWARDED_ALLOW_IPS must name the proxy in front of the console")
        if not (s.console_key_roots or s.console_takes_synced_keys):
            raise RuntimeError(
                "CORE_CONSOLE_KEY_ROOTS must name the makers of keys, or"
                " CORE_CONSOLE_TAKES_SYNCED_KEYS allow any"
            )
    logs.configure(s.cell)
    tracing.configure("console", s.otlp_endpoint if s.env != "test" else None)
    app = FastAPI(
        title="Stratum operator console", version="1", lifespan=_lifespan,
        openapi_url=None, docs_url=None, redoc_url=None,
    )  # fmt: skip
    errors.install(app)
    for part in (staff, organizations, ai, health):
        app.include_router(part.router)

    @app.get("/health", include_in_schema=False)
    async def _health(request: Request) -> dict[str, str]:
        async with request.app.state.store.begin() as do:
            await do.one("SELECT 1")
        return {"status": "ok"}

    if s.console_files:
        app.mount("/", StaticFiles(directory=s.console_files, html=True))
    app.add_middleware(Guard, origins=frozenset({s.console_url}))
    app.add_middleware(Closed)
    return app
