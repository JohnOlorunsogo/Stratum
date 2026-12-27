"""What an outside program such as Prometheus reads to see how things go. It is served on a port of
its own that nobody outside can reach, and names no person and no organization."""

from prometheus_client import Counter, Gauge, Histogram, disable_created_metrics, start_http_server
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

disable_created_metrics()  # type: ignore[no-untyped-call]

# The limits are those of the speed targets, and a few around them
REQUESTS = Histogram(
    "stratum_request_seconds", "Requests, by kind of address and how they ended",
    ["method", "route", "outcome"], buckets=(0.05, 0.1, 0.2, 0.3, 0.5, 1, 2, 5, 10),
)  # fmt: skip
UNCHECKED = Counter(
    "stratum_permission_failures", "Questions that the permission engine did not answer"
)

WAITING = Gauge("stratum_oldest_event_seconds", "How long the oldest event waits to be passed on")
BEHIND = Gauge("stratum_reader_behind", "Events that a reader has yet to see", ["reader"])
HELD = Gauge("stratum_held_events", "Events that a reader failed at", ["reader"])
FAILING = Gauge("stratum_job_failing", "1 while a job fails", ["step"])
SILENT = Gauge("stratum_job_silent_seconds", "How far past its time a job is", ["step"])
UNSENT = Gauge("stratum_changes_not_backed_up", "1 while the database cannot send its changes away")
MEASURED = Gauge("stratum_measured_at_seconds", "When all of these were last looked at")
ALTERED = Gauge("stratum_audit_logs_altered", "Audit logs that do not add up")


def method_of(said: str) -> str:
    """Anyone can send any word, and each new one would be kept."""
    return said if said in ("GET", "POST", "PATCH", "PUT", "DELETE") else "other"


def outcome(status: int) -> str:
    return "failed" if status >= 500 else "refused" if status >= 400 else "done"


def serve(port: int | None) -> None:
    if port:
        start_http_server(port)


async def look(engine: AsyncEngine) -> int:
    """A job. How Background itself is doing."""
    async with engine.connect() as conn:
        WAITING.set(
            await conn.scalar(
                text(
                    "SELECT coalesce(extract(epoch FROM now() - min(created_at)), 0)"
                    " FROM events.outbox WHERE published_at IS NULL"
                )
            )
            or 0
        )
        for r in await conn.execute(
            text(
                "SELECT p.reader, h.position - p.position AS behind, (SELECT count(*)"
                "  FROM events.held e WHERE e.reader = p.reader AND e.replayed_at IS NULL) AS held"
                " FROM events.reader_position p, events.log_head h"
            )
        ):
            BEHIND.labels(r.reader).set(r.behind)
            HELD.labels(r.reader).set(r.held)
        for r in await conn.execute(
            text(
                "SELECT name, failed_at IS NOT NULL AS failing, greatest(0, extract(epoch FROM"
                " now() - ran_at) - idle_secs) AS late FROM events.job"
            )
        ):
            FAILING.labels(r.name).set(r.failing)
            SILENT.labels(r.name).set(r.late or 0)
        UNSENT.set(
            await conn.scalar(
                text(
                    "SELECT coalesce(last_failed_time > coalesce(last_archived_time,"
                    " '-infinity'), false)::int FROM pg_stat_archiver"
                )
            )
            or 0
        )
        ALTERED.set(
            await conn.scalar(
                text(
                    "SELECT (SELECT count(*) FROM jsonb_object_keys(broken))"
                    " FROM platform.audit_check ORDER BY checked_at DESC LIMIT 1"
                )
            )
            or 0
        )
    MEASURED.set_to_current_time()
    return 0
