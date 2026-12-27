"""What stays of a project that was removed for good: only what someone approved."""

from uuid import UUID

from core.file.public import drop_receipts
from core.kit.db import Module, Tx
from core.kit.events import Envelope, Reader
from core.kit.runtime import Runtime
from core.work.public import PROJECT_PURGED


class PurgedProjects(Reader):
    """Approved time and expenses are records of what was worked, spent and billed. The law makes
    firms keep those for years, so they outlive their project. The rest goes with it."""

    name = "time_budget.purged"
    topics = ("work.events",)
    module = Module.TIME_BUDGET
    runtime: Runtime

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type != PROJECT_PURGED.name:
            return
        which = {"org": event.orgid, "p": UUID(event.subject)}
        for sql in (
            "running_timer WHERE org_id = :org AND project_id = :p",
            "time_entry WHERE org_id = :org AND project_id = :p AND state <> 'approved'",
            "timesheet WHERE org_id = :org AND project_id = :p AND state <> 'approved'",
            # With its levels
            "budget WHERE org_id = :org AND project_id = :p",
            # With its rates. Approved time carries the one it was approved with
            "rate_card WHERE org_id = :org AND project_id = :p",
        ):
            await tx.run(f"DELETE FROM time_budget.{sql}", **which)  # noqa: S608
        await tx.run(
            "DELETE FROM time_budget.expense e WHERE org_id = :org AND project_id = :p"
            " AND approved_at IS NULL AND NOT EXISTS (SELECT FROM time_budget.billing_line b"
            "   WHERE b.org_id = e.org_id AND b.expense_id = e.id)",
            **which,
        )
        kept = await tx.all(
            "SELECT receipt_id FROM time_budget.expense"
            " WHERE org_id = :org AND project_id = :p AND receipt_id IS NOT NULL",
            **which,
        )
        # Also those that never came to belong to an expense. Doing it twice does no harm, should
        # this event come again
        await drop_receipts(
            self.runtime, event.orgid, UUID(event.subject), keep=[r.receipt_id for r in kept]
        )
