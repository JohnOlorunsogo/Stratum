"""Time that someone worked. Open until it is submitted, and locked for good once approved."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel

from core.kit import audit, events
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.time_budget.base import Stale, org_of, read
from core.time_budget.happenings import TIME_CHANGED, TimeData

State = Literal["open", "submitted", "approved"]
MINUTE, DAY = 60, 86400


class Entry(BaseModel):
    id: UUID
    user_id: UUID
    project_id: UUID
    task_id: UUID | None
    worked_on: date
    seconds: int
    billable: bool
    note: str | None
    state: State
    timesheet_id: UUID | None
    corrects_id: UUID | None
    version: int
    created_by: UUID
    created_at: datetime


_ENTRY = ", ".join(Entry.model_fields)
# Column names come from this list, never from the request
EDITABLE = ("project_id", "task_id", "worked_on", "seconds", "billable", "note")


def _hours(seconds: int) -> str:
    return f"{seconds / 3600:.2f} h"


def locked() -> Problem:
    return Problem(409, "time_locked", "This time was submitted, so it cannot be changed")


async def told(tx: Tx, entry: Entry, changed: list[str], *, project_id: UUID | None = None) -> None:
    await events.emit(
        tx, TIME_CHANGED, subject=entry.id, key=project_id or entry.project_id,
        data=TimeData(version=entry.version, changed=changed, people=[entry.user_id]),
    )  # fmt: skip


async def find(
    tx: Tx, *, user_id: UUID | None = None, project_id: UUID | None = None,
    task_id: UUID | None = None, timesheet_id: UUID | None = None,
    first: date | None = None, last: date | None = None,
    after: tuple[date, UUID] | None = None, limit: int = 2000,
) -> list[Entry]:  # fmt: skip
    """Newest day first."""
    rows = await tx.all(
        f"SELECT {_ENTRY} FROM time_budget.time_entry WHERE org_id = :org"  # noqa: S608
        " AND (CAST(:who AS uuid) IS NULL OR user_id = :who)"
        " AND (CAST(:p AS uuid) IS NULL OR project_id = :p)"
        " AND (CAST(:t AS uuid) IS NULL OR task_id = :t)"
        " AND (CAST(:sheet AS uuid) IS NULL OR timesheet_id = :sheet)"
        " AND (CAST(:first AS date) IS NULL OR worked_on >= :first)"
        " AND (CAST(:last AS date) IS NULL OR worked_on <= :last)"
        " AND (CAST(:day AS date) IS NULL OR (worked_on, id) < (:day, CAST(:id AS uuid)))"
        " ORDER BY worked_on DESC, id DESC LIMIT :limit",
        org=org_of(tx), who=user_id, p=project_id, t=task_id, sheet=timesheet_id,
        first=first, last=last, day=after[0] if after else None, id=after[1] if after else None,
        limit=limit,
    )  # fmt: skip
    return [read(Entry, r) for r in rows]


async def get(tx: Tx, entry_id: UUID, *, lock: bool = False) -> Entry:
    row = await tx.one(
        f"SELECT {_ENTRY} FROM time_budget.time_entry"  # noqa: S608
        f" WHERE org_id = :org AND id = :id{' FOR UPDATE' if lock else ''}",
        org=org_of(tx), id=entry_id,
    )  # fmt: skip
    if row is None:
        raise not_found()
    return read(Entry, row)


# More than anyone notes down in a day, and few enough that an approver is shown every one
MOST_A_DAY = 200


async def _room(tx: Tx, user_id: UUID, day: date) -> None:
    if (
        await tx.value(
            "SELECT count(*) FROM time_budget.time_entry"
            " WHERE org_id = :org AND user_id = :who AND worked_on = :day",
            org=org_of(tx), who=user_id, day=day,
        )
        >= MOST_A_DAY
    ):  # fmt: skip
        raise Problem(409, "day_full", f"A day holds at most {MOST_A_DAY} entries")


async def add(
    tx: Tx, *, user_id: UUID, project_id: UUID, task_id: UUID | None, worked_on: date,
    seconds: int, billable: bool, note: str | None, corrects_id: UUID | None = None,
    forced: bool = False,
) -> Entry:  # fmt: skip
    entry_id = uuid7()
    if not forced:
        await _room(tx, user_id, worked_on)
    await tx.run(
        "INSERT INTO time_budget.time_entry (org_id, id, user_id, project_id, task_id, worked_on,"
        "   seconds, billable, note, corrects_id, created_by)"
        " VALUES (:org, :id, :who, :p, :t, :day, :seconds, :billable, :note, :corrects, :by)",
        org=org_of(tx), id=entry_id, who=user_id, p=project_id, t=task_id, day=worked_on,
        seconds=seconds, billable=billable, note=note, corrects=corrects_id,
        by=tx.user_id or user_id,
    )  # fmt: skip
    entry = await get(tx, entry_id)
    await told(tx, entry, ["created"])
    return entry


async def change(tx: Tx, entry_id: UUID, version: int, values: dict[str, Any]) -> Entry:
    """Raises Stale when it changed since."""
    now = await get(tx, entry_id, lock=True)
    if now.version != version:
        raise Stale(now, now.version)
    if now.state != "open":
        raise locked()
    if now.corrects_id is not None:
        raise Problem(409, "is_correction", "Delete this correction and correct the time again")
    new = {f: v for f, v in values.items() if f in EDITABLE and getattr(now, f) != v}
    if not new:
        return now
    if "worked_on" in new:
        await _room(tx, now.user_id, new["worked_on"])
    sets = ", ".join(f"{f} = :{f}" for f in new)
    await tx.run(
        f"UPDATE time_budget.time_entry SET {sets}, version = version + 1"  # noqa: S608
        " WHERE org_id = :org AND id = :id",
        org=org_of(tx), id=entry_id, **new,
    )  # fmt: skip
    entry = await get(tx, entry_id)
    await told(tx, entry, list(new))
    if entry.project_id != now.project_id:
        await told(tx, entry, ["project_id"], project_id=now.project_id)
    return entry


async def remove(tx: Tx, entry_id: UUID) -> None:
    """A correction goes as a whole, and only the newest one: each starts where the one before it
    ended."""
    now = await get(tx, entry_id)
    if now.corrects_id is None:
        gone = [await get(tx, entry_id, lock=True)]
    else:
        # The same lock as `correct` takes, so nobody corrects again meanwhile
        await get(tx, now.corrects_id, lock=True)
        rows = await tx.all(
            f"SELECT {_ENTRY} FROM time_budget.time_entry"  # noqa: S608
            " WHERE org_id = :org AND corrects_id = :id AND created_at >= :at"
            " ORDER BY id FOR UPDATE",
            org=org_of(tx), id=now.corrects_id, at=now.created_at,
        )  # fmt: skip
        gone = [read(Entry, r) for r in rows]
        if entry_id not in {e.id for e in gone}:
            raise not_found()
        if any(e.created_at > now.created_at for e in gone):
            raise Problem(409, "corrected_since", "Delete the newer correction first")
    if any(e.state != "open" for e in gone):
        raise locked()
    await tx.run(
        "DELETE FROM time_budget.time_entry WHERE org_id = :org AND id = ANY(:ids)",
        org=org_of(tx), ids=[e.id for e in gone],
    )  # fmt: skip
    for e in gone:
        await told(tx, e.model_copy(update={"version": e.version + 1}), ["removed"])


async def correct(
    tx: Tx, entry_id: UUID, *, seconds: int, billable: bool, note: str
) -> list[Entry]:
    """Say what approved time should have been. The approved entry stays as it is: new ones on the
    same day hold the difference, and go through approval like any other time."""
    # A lock on the original makes two corrections wait for each other
    was = await get(tx, entry_id, lock=True)
    if was.corrects_id is not None:
        raise Problem(409, "is_correction", "Correct the original entry, not its correction")
    if was.state != "approved":
        raise Problem(409, "not_approved", "This time is not approved yet, so change it directly")
    net = {True: 0, False: 0}
    net[was.billable] += was.seconds
    for r in await tx.all(
        "SELECT billable, sum(seconds) AS seconds FROM time_budget.time_entry"
        " WHERE org_id = :org AND corrects_id = :id GROUP BY billable",
        org=org_of(tx), id=entry_id,
    ):  # fmt: skip
        net[r.billable] += int(r.seconds)
    wanted = {billable: seconds, not billable: 0}
    made = [
        await add(
            tx, user_id=was.user_id, project_id=was.project_id, task_id=was.task_id,
            worked_on=was.worked_on, seconds=wanted[kind] - net[kind], billable=kind, note=note,
            corrects_id=entry_id,
        )
        for kind in (True, False)
        if wanted[kind] != net[kind]
    ]  # fmt: skip
    if not made:
        raise Problem(409, "nothing_to_correct", "The time already says this")
    if tx.user_id != was.user_id:
        await audit.record(
            tx, "time.corrected", target=entry_id, kind="time_entry", project=str(was.project_id),
            person=str(was.user_id), before=_hours(sum(net.values())),
            after=_hours(seconds),
        )  # fmt: skip
    return made
