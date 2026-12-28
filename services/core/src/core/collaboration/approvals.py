"""Asks clients to approve exact versions of files, and milestones. Every round is kept as it was
decided."""

from collections.abc import Collection, Sequence
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from core.collaboration.base import Matter, org_of
from core.collaboration.happenings import (
    APPROVAL_DECIDED,
    APPROVAL_REQUESTED,
    APPROVAL_WITHDRAWN,
    ApprovalData,
    Standing,
)
from core.kit import audit, events
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventType

Decision = Literal["approved", "changes_requested"]


class Round(BaseModel):
    number: int
    # Exactly this version of the file. Null for a milestone
    file_version: int | None
    # As it was called and planned when they were asked
    title: str
    due_on: date | None
    note: str | None
    wanted_by: date | None
    asked_by: UUID
    asked_at: datetime
    state: Literal["asked", "approved", "changes_requested", "withdrawn"]
    # Who decided, or took it back
    decided_by: UUID | None
    decided_name: str | None
    decided_at: datetime | None
    reason: str | None


class Approval(BaseModel):
    id: UUID
    project_id: UUID
    about: Matter
    about_id: UUID
    # Newest first
    rounds: list[Round]

    @property
    def open(self) -> Round | None:
        return next((r for r in self.rounds if r.state == "asked"), None)

    @property
    def standing(self) -> Standing | None:
        """Where it is now. A round that was taken back counts as if nobody had asked."""
        for r in self.rounds:
            if r.state != "withdrawn":
                return r.state
        return None


def still_open() -> Problem:
    return Problem(409, "already_asked", "The client was asked before and has not decided yet")


_ROUND = ", ".join(Round.model_fields)


async def _with_rounds(tx: Tx, rows: Sequence[Any]) -> list[Approval]:
    rounds: dict[UUID, list[Round]] = {}
    for r in await tx.all(
        f"SELECT approval_id, {_ROUND} FROM collaboration.approval_round"  # noqa: S608
        " WHERE org_id = :org AND approval_id = ANY(:ids) ORDER BY number DESC",
        org=org_of(tx), ids=[r.id for r in rows],
    ):  # fmt: skip
        rounds.setdefault(r.approval_id, []).append(Round.model_validate(r, from_attributes=True))
    return [
        Approval(
            id=r.id, project_id=r.project_id, about=r.about, about_id=r.about_id,
            rounds=rounds.get(r.id, []),
        )
        for r in rows
    ]  # fmt: skip


async def find(tx: Tx, approval_id: UUID, *, lock: bool = False) -> Approval | None:
    rows = await tx.all(
        "SELECT id, project_id, about, about_id FROM collaboration.approval"  # noqa: S608
        f" WHERE org_id = :org AND id = :id {'FOR NO KEY UPDATE' if lock else ''}",
        org=org_of(tx), id=approval_id,
    )  # fmt: skip
    found = await _with_rounds(tx, rows)
    return found[0] if found else None


async def of_project(
    tx: Tx, project_id: UUID, limit: int, before: UUID | None = None
) -> list[Approval]:
    rows = await tx.all(
        "SELECT id, project_id, about, about_id FROM collaboration.approval"
        " WHERE org_id = :org AND project_id = :p"
        " AND (CAST(:before AS uuid) IS NULL OR id < :before)"
        " ORDER BY id DESC LIMIT :limit",
        org=org_of(tx), p=project_id, before=before, limit=limit,
    )  # fmt: skip
    return await _with_rounds(tx, rows)


async def open_in(tx: Tx, projects: Collection[UUID]) -> dict[UUID, int]:
    """How many wait for a decision, by project."""
    rows = await tx.all(
        "SELECT a.project_id, count(*) AS n FROM collaboration.approval a"
        " JOIN collaboration.approval_round r"
        "   ON r.org_id = a.org_id AND r.approval_id = a.id AND r.state = 'asked'"
        " WHERE a.org_id = :org AND a.project_id = ANY(:ids) GROUP BY 1",
        org=org_of(tx), ids=list(projects),
    )  # fmt: skip
    return {r.project_id: r.n for r in rows}


async def asked_about(tx: Tx, projects: Collection[UUID]) -> set[UUID]:
    rows = await tx.all(
        "SELECT a.about_id FROM collaboration.approval a JOIN collaboration.approval_round r"
        "   ON r.org_id = a.org_id AND r.approval_id = a.id AND r.state = 'asked'"
        " WHERE a.org_id = :org AND a.project_id = ANY(:ids)",
        org=org_of(tx), ids=list(projects),
    )  # fmt: skip
    return {r.about_id for r in rows}


class Asked(BaseModel):
    """Something a client still has to decide on."""

    project_id: UUID
    about_id: UUID
    asked_at: datetime


async def asked_since(tx: Tx, projects: Collection[UUID]) -> list[Asked]:
    rows = await tx.all(
        "SELECT a.project_id, a.about_id, r.asked_at FROM collaboration.approval a"
        " JOIN collaboration.approval_round r"
        "   ON r.org_id = a.org_id AND r.approval_id = a.id AND r.state = 'asked'"
        " WHERE a.org_id = :org AND a.project_id = ANY(:ids)",
        org=org_of(tx), ids=list(projects),
    )  # fmt: skip
    return [Asked.model_validate(r, from_attributes=True) for r in rows]


async def about(tx: Tx, matter: Matter, about_id: UUID) -> list[Approval]:
    """In every project it was in."""
    rows = await tx.all(
        "SELECT id, project_id, about, about_id FROM collaboration.approval"
        " WHERE org_id = :org AND about = :about AND about_id = :id",
        org=org_of(tx), about=matter, id=about_id,
    )  # fmt: skip
    return await _with_rounds(tx, rows)


async def on_record(tx: Tx, matter: Matter, ids: Collection[UUID]) -> set[UUID]:
    """Those a client has decided on, in whatever way."""
    rows = await tx.all(
        "SELECT DISTINCT a.about_id FROM collaboration.approval a"
        " JOIN collaboration.approval_round r ON r.org_id = a.org_id AND r.approval_id = a.id"
        "   AND r.state IN ('approved', 'changes_requested')"
        " WHERE a.org_id = :org AND a.about = :about AND a.about_id = ANY(:ids)",
        org=org_of(tx), about=matter, ids=list(ids),
    )  # fmt: skip
    return {r.about_id for r in rows}


async def _tell(tx: Tx, kind: EventType[ApprovalData], a: Approval, number: int) -> None:
    this = next(r for r in a.rounds if r.number == number)
    await events.emit(
        tx, kind, subject=a.id, key=a.project_id,
        data=ApprovalData(
            version=number, about=a.about, about_id=a.about_id, standing=a.standing,
            asked_by=this.asked_by,
        ),
    )  # fmt: skip


async def ask(
    tx: Tx, *, project_id: UUID, matter: Matter, about_id: UUID, title: str,
    due_on: date | None, file_version: int | None, note: str | None, wanted_by: date | None,
) -> Approval:  # fmt: skip
    """Share it with the clients first: nobody can approve what they cannot see."""
    which = {"org": org_of(tx), "p": project_id, "about": matter, "id": about_id}
    await tx.run(
        "INSERT INTO collaboration.approval (org_id, project_id, about, about_id)"
        " VALUES (:org, :p, :about, :id) ON CONFLICT DO NOTHING",
        **which,
    )
    approval_id: UUID = await tx.value(
        "SELECT id FROM collaboration.approval WHERE org_id = :org AND project_id = :p"
        " AND about = :about AND about_id = :id FOR NO KEY UPDATE",
        **which,
    )
    was = await find(tx, approval_id)
    assert was  # noqa: S101
    if was.open:
        raise still_open()
    number = was.rounds[0].number + 1 if was.rounds else 1
    await tx.run(
        "INSERT INTO collaboration.approval_round (org_id, approval_id, number, file_version,"
        "   title, due_on, note, wanted_by, asked_by)"
        " VALUES (:org, :id, :n, :version, :title, :due, :note, :wanted, :me)",
        org=org_of(tx), id=approval_id, n=number, version=file_version, title=title, due=due_on,
        note=note, wanted=wanted_by, me=tx.user_id,
    )  # fmt: skip
    return await _saved(tx, approval_id, number, APPROVAL_REQUESTED, "approval.requested")


async def _saved(
    tx: Tx, approval_id: UUID, number: int, kind: EventType[ApprovalData], action: audit.Action,
    **more: str,
) -> Approval:  # fmt: skip
    made = await find(tx, approval_id)
    assert made  # noqa: S101
    await _tell(tx, kind, made, number)
    await audit.record(
        tx, action, target=approval_id, kind="approval", project=str(made.project_id),
        about=str(made.about_id), round=str(number), **more,
    )  # fmt: skip
    return made


async def decide(
    tx: Tx, approval_id: UUID, number: int, decision: Decision, reason: str | None, name: str
) -> Approval:
    """The first one to decide does so for all of them."""
    was = await find(tx, approval_id, lock=True)
    if was is None:
        raise not_found()
    this = next((r for r in was.rounds if r.number == number), None)
    if this is None:
        raise not_found()
    if this.state == decision and this.decided_by == tx.user_id:
        # The same click twice
        return was
    if this.state != "asked":
        raise Problem(409, "already_decided", "This was decided or taken back already")
    await _close(tx, approval_id, number, decision, reason, name)
    return await _saved(
        tx, approval_id, number, APPROVAL_DECIDED, "approval.decided", decision=decision
    )


async def withdraw(tx: Tx, approval_id: UUID, name: str | None = None) -> Approval:
    was = await find(tx, approval_id, lock=True)
    if was is None:
        raise not_found()
    if was.open is None:
        raise Problem(409, "nothing_open", "There is nothing the client still has to decide")
    await _close(tx, approval_id, was.open.number, "withdrawn", None, name)
    return await _saved(tx, approval_id, was.open.number, APPROVAL_WITHDRAWN, "approval.withdrawn")


async def _close(
    tx: Tx, approval_id: UUID, number: int, state: str, reason: str | None, name: str | None
) -> None:
    await tx.run(
        "UPDATE collaboration.approval_round SET state = :state, decided_by = :me,"
        "   decided_name = :name, decided_at = now(), reason = :reason"
        " WHERE org_id = :org AND approval_id = :id AND number = :n",
        org=org_of(tx), id=approval_id, n=number, state=state, me=tx.user_id, name=name,
        reason=reason,
    )  # fmt: skip


async def purge(tx: Tx, project_id: UUID) -> None:
    """Its project is gone for good."""
    await tx.run(
        "DELETE FROM collaboration.approval WHERE org_id = :org AND project_id = :p",
        org=org_of(tx),
        p=project_id,
    )
