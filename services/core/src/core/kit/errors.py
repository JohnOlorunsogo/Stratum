"""One error shape for the whole API (RFC 9457)."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.errors import DeadlockDetected, LockNotAvailable, QueryCanceled
from sqlalchemy.exc import DataError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.exceptions import HTTPException

from core.kit.logs import current_trace_id, log


class Problem(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        title: str,
        *,
        headers: dict[str, str] | None = None,
        **extra: Any,
    ) -> None:
        super().__init__(title)
        self.status, self.code, self.title = status, code, title
        self.headers, self.extra = headers, extra


def not_found() -> Problem:
    """Also the answer when access is refused, so outsiders cannot learn a record exists."""
    return Problem(404, "not_found", "Not found")


def problem_response(
    status: int, code: str, title: str, headers: dict[str, str] | None = None, **extra: Any
) -> JSONResponse:
    body = {
        "type": f"urn:problem:{code}",
        "title": title,
        "status": status,
        "code": code,
        "trace_id": current_trace_id(),
        **jsonable_encoder(extra),
    }
    return JSONResponse(body, status, headers, media_type="application/problem+json")


def too_busy() -> JSONResponse:
    return problem_response(
        503, "busy", "Too much is going on. Try again in a moment", {"Retry-After": "2"}
    )


def install(app: FastAPI) -> None:
    @app.exception_handler(Problem)
    async def _problem(_: Request, e: Problem) -> JSONResponse:
        return problem_response(e.status, e.code, e.title, e.headers, **e.extra)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, e: RequestValidationError) -> JSONResponse:
        # Input values are left out: they may hold passwords or client content
        errors = [
            {"at": list(x["loc"]), "message": x["msg"], "kind": x["type"]} for x in e.errors()
        ]
        return problem_response(422, "invalid_request", "The request is not valid", errors=errors)

    @app.exception_handler(HTTPException)
    async def _http(_: Request, e: HTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(e.status_code, "http_error")
        headers = dict(e.headers) if e.headers else None
        return problem_response(e.status_code, code, str(e.detail), headers)

    @app.exception_handler(DataError)
    async def _unsavable(request: Request, e: DataError) -> JSONResponse:
        # The one character PostgreSQL cannot keep, in any field or address of any request
        if "NUL (0x00)" in str(e.orig) or "\\u0000" in str(e.orig):
            return problem_response(
                422, "invalid_character", "The text holds a character that cannot be saved"
            )
        return await _crash(request, e)

    @app.exception_handler(OperationalError)
    async def _busy(request: Request, e: OperationalError) -> JSONResponse:
        # Someone else's long change holds what this one needs. Nothing was saved, so try again
        if isinstance(e.orig, (LockNotAvailable, DeadlockDetected)):
            log.warning("gave up waiting for a lock", extra={"path": request.url.path})
            return problem_response(
                503, "busy", "Someone is changing a lot here. Try again in a moment",
                {"Retry-After": "2"},
            )  # fmt: skip
        if isinstance(e.orig, QueryCanceled):
            # The database stopped it after 5 seconds, and nothing was saved here either. Often many
            # small changes that queued for one row. An error in the log, as it may be a slow query
            log.error("a statement took too long", extra={"path": request.url.path}, exc_info=e)
            return too_busy()
        return await _crash(request, e)

    @app.exception_handler(PoolTimeout)
    async def _full(request: Request, _: PoolTimeout) -> JSONResponse:
        # Not a crash: its trace says nothing, and writing out thousands makes a full Core fuller
        log.warning("no database connection came free", extra={"path": request.url.path})
        return too_busy()

    @app.exception_handler(Exception)
    async def _crash(request: Request, e: Exception) -> JSONResponse:
        log.error("request failed", extra={"path": request.url.path}, exc_info=e)
        return problem_response(500, "internal_error", "Something went wrong")
