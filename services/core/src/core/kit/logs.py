"""JSON logs. Every line carries the cell, the organization and the trace."""

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from uuid import UUID

from opentelemetry import trace

current_org: ContextVar[UUID | None] = ContextVar("current_org", default=None)
log = logging.getLogger("core")
_STANDARD = set(vars(logging.makeLogRecord({}))) | {"message", "taskName"}


def current_trace_id() -> str | None:
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


# PostgreSQL adds the values that did not fit, and those can be somebody's address
_VALUES = re.compile(r"^(DETAIL|CONTEXT|LINE \d+):.*(\n[ \t]+\^.*)?$", re.M)


def without_values(error: str) -> str:
    return _VALUES.sub(r"\1: left out", error)


class _Json(logging.Formatter):
    def __init__(self, cell: int) -> None:
        super().__init__()
        self._cell = cell

    def format(self, record: logging.LogRecord) -> str:
        org = current_org.get()
        line = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "message": record.getMessage(),
            "cell": self._cell,
            "org": str(org) if org else None,
            "trace_id": current_trace_id(),
            **{k: v for k, v in vars(record).items() if k not in _STANDARD},
        }
        if record.exc_info:
            line["error"] = without_values(self.formatException(record.exc_info))
        return json.dumps(line, default=str)


def configure(cell: int) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_Json(cell))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)
