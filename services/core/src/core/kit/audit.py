"""What goes on the audit log. Modules record; the platform module keeps.

    await audit.record(tx, "member.removed", target=user_id)

The record is an event in the same transaction as the change, so neither exists without the other.
"""

from typing import Literal
from uuid import UUID

from core.kit import events
from core.kit.caller import current_caller
from core.kit.db import Tx
from core.kit.events import EventData

Action = Literal[
    "session.started",
    "session.failed",
    "session.ended",
    "method.added",
    "method.removed",
    "recovery_codes.created",
    "account.reset_started",
    "account.reset",
    "organization.created",
    "organization.changed",
    "organization.approved",
    "organization.refused",
    "organization.suspended",
    "organization.reopened",
    "organization.restored",
    "organization.closing",
    "organization.kept",
    "dashboard.changed",
    "support.allowed",
    "support.ended",
    "support.looked",
    "export.asked",
    "export.opened",
    "export.removed",
    "ownership.transferred",
    "plan.changed",
    "member.added",
    "member.changed",
    "member.removed",
    "member.unlocked",
    "invitation.sent",
    "invitation.withdrawn",
    "domain.added",
    "domain.verified",
    "domain.failed",
    "domain.changed",
    "domain.removed",
    "sso.saved",
    "sso.tested",
    "sso.changed",
    "sso.removed",
    "sso.passed",
    "join.requested",
    "join.approved",
    "join.refused",
    "project.members_changed",
    "project.access_taken",
    "project.visibility_changed",
    "project.archived",
    "project.unarchived",
    "project.deleted",
    "project.restored",
    "project.exported",
    "task.trashed",
    "task.restored",
    "client.created",
    "client.changed",
    "client.removed",
    "team.created",
    "team.changed",
    "team.removed",
    "calendar.created",
    "calendar.changed",
    "calendar.removed",
    "template.created",
    "template.changed",
    "template.version_saved",
    "template.removed",
    "time.corrected",
    "timesheet.approved",
    "timesheet.returned",
    "job_role.created",
    "job_role.renamed",
    "job_role.removed",
    "job_role.changed",
    "rate_card.changed",
    "rate_card.removed",
    "budget.changed",
    "expense.changed",
    "expense.approved",
    "expense.reopened",
    "billing.exported",
    "billing.cancelled",
    "comment.removed",
    "item.shared",
    "item.unshared",
    "approval.requested",
    "approval.withdrawn",
    "approval.decided",
    "file.deleted",
    "file.blocked",
    "audit.exported",
    "api_key.created",
    "api_key.ended",
    "ai.switched_on",
    "ai.switched_off",
    "ai.connected",
    "ai.disconnected",
    "ai.model_chosen",
    "ai.limit_changed",
    "ai.records_deleted",
]
Target = Literal[
    "user",
    "organization",
    "invitation",
    "domain",
    "session",
    "project",
    "team",
    "client",
    "task",
    "calendar",
    "template",
    "time_entry",
    "timesheet",
    "job_role",
    "rate_card",
    "expense",
    "billing",
    "comment",
    "file",
    "approval",
    "api_key",
    "ai_connection",
]


class AuditData(EventData):
    version: int = 1
    action: Action
    target_kind: Target
    ip: str | None
    device: str | None
    # Short facts such as a role or a sign-in method. Never names, addresses or content.
    detail: dict[str, str]


RECORDED = events.define("audit.action.recorded", "audit.events", AuditData)


async def record(
    tx: Tx,
    action: Action,
    *,
    target: UUID,
    kind: Target = "user",
    **detail: str | None,
) -> None:
    assert tx.org_id is not None  # noqa: S101
    caller = current_caller.get()
    await events.emit(
        tx,
        RECORDED,
        subject=target,
        key=tx.org_id,
        data=AuditData(
            action=action,
            target_kind=kind,
            ip=caller.ip,
            device=caller.device,
            detail={k: v for k, v in detail.items() if v is not None},
        ),
    )
