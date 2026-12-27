"""What happens to someone's time when they leave the organization."""

from datetime import timedelta
from uuid import UUID

from core.identity.public import MEMBER_ENDED
from core.kit.db import Module, Tx
from core.kit.events import Envelope, Reader
from core.time_budget import sheets, timer
from core.time_budget.base import org_of


class LeaversTime(Reader):
    """Their timer stops and is saved, and what they had not submitted goes to the approvers, so
    the hours they worked are neither lost nor stuck."""

    name = "time_budget.leavers"
    topics = ("identity.events",)
    module = Module.TIME_BUDGET

    async def handle(self, tx: Tx, event: Envelope) -> None:
        if event.type != MEMBER_ENDED.name:
            return
        who = UUID(event.subject)
        if await tx.value(
            "SELECT true FROM time_budget.running_timer WHERE org_id = :org AND user_id = :who"
            " AND started_at <= CAST(:at AS timestamptz)",
            org=org_of(tx), who=who, at=event.time,
        ):  # fmt: skip
            await timer.stop(tx, who, seconds=None, forced=True)
        days = await tx.all(
            "SELECT DISTINCT worked_on FROM time_budget.time_entry"
            " WHERE org_id = :org AND user_id = :who AND state = 'open'",
            org=org_of(tx), who=who,
        )  # fmt: skip
        for week in sorted({d.worked_on - timedelta(days=d.worked_on.weekday()) for d in days}):
            await sheets.submit(tx, who, week)
