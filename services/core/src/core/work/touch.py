"""Records that something about a project as a whole changed: its version, event and history."""

from uuid import UUID

from core.kit import events
from core.kit.db import Tx
from core.kit.events import EventData
from core.work import history
from core.work.base import archived, org_of
from core.work.happenings import PROJECT_CHANGED
from core.work.history import Changed


async def project(
    tx: Tx, project_id: UUID, field: str, change: Changed, *, archived_too: bool = False
) -> None:
    row = await tx.one(
        "UPDATE work.project SET version = version + 1"
        " WHERE org_id = :org AND id = :p RETURNING version, archived_at",
        org=org_of(tx), p=project_id,
    )  # fmt: skip
    assert row is not None  # noqa: S101
    if row.archived_at and not archived_too:
        raise archived()
    await events.emit(
        tx, PROJECT_CHANGED, subject=project_id, key=project_id,
        data=EventData(version=row.version, changed=[field]),
    )  # fmt: skip
    await history.note(tx, project_id, None, [change])
