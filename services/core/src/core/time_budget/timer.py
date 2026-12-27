"""The running timer. One for each person, over all their organizations."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel

from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.time_budget import entries
from core.time_budget.base import Stale, read
from core.time_budget.entries import DAY, MINUTE, Entry

# Past this it was most likely forgotten, so nobody's word is taken for how long it was but theirs
LONG = 10 * 3600


class Timer(BaseModel):
    org_id: UUID
    project_id: UUID
    task_id: UUID | None
    billable: bool
    note: str | None
    started_at: datetime
    started_on: date
    version: int


class _Running(Timer):
    elapsed: int


async def _mine(tx: Tx, user_id: UUID, *, lock: bool = False) -> _Running | None:
    row = await tx.one(
        "SELECT org_id, project_id, task_id, billable, note, started_at, started_on, version,"  # noqa: S608
        "   greatest(0, extract(epoch FROM clock_timestamp() - started_at))::int AS elapsed"
        f" FROM time_budget.running_timer WHERE user_id = :me{' FOR UPDATE' if lock else ''}",
        me=user_id,
    )  # fmt: skip
    return read(_Running, row) if row else None


async def running(tx: Tx, user_id: UUID) -> Timer | None:
    return await _mine(tx, user_id)


async def _alone(tx: Tx, user_id: UUID) -> None:
    """Two starts at once wait for each other, even when nothing runs yet."""
    await tx.run("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))", key=f"timer:{user_id}")


async def start(
    tx: Tx, user_id: UUID, *, project_id: UUID, task_id: UUID | None, billable: bool,
    note: str | None, today: date, seconds: int | None,
) -> Timer:  # fmt: skip
    """Stops and saves the one that runs. `seconds` says how long that one really was."""
    await _alone(tx, user_id)
    if await _mine(tx, user_id):
        await stop(tx, user_id, seconds=seconds)
    await tx.run(
        "INSERT INTO time_budget.running_timer"
        " (user_id, org_id, project_id, task_id, billable, note, started_on)"
        " VALUES (:me, :org, :p, :t, :billable, :note, :today)",
        me=user_id, org=tx.org_id, p=project_id, t=task_id, billable=billable, note=note,
        today=today,
    )  # fmt: skip
    timer = await running(tx, user_id)
    assert timer is not None  # noqa: S101
    return timer


async def change(tx: Tx, user_id: UUID, version: int, values: dict[str, object]) -> Timer:
    now = await _mine(tx, user_id, lock=True)
    if now is None or now.org_id != tx.org_id:
        raise not_found()
    if now.version != version:
        raise Stale(Timer.model_validate(now.model_dump(exclude={"elapsed"})), now.version)
    new = now.model_copy(update=values)
    await tx.run(
        "UPDATE time_budget.running_timer SET billable = :billable, note = :note,"
        " version = version + 1 WHERE user_id = :me",
        me=user_id, billable=new.billable, note=new.note,
    )  # fmt: skip
    timer = await running(tx, user_id)
    assert timer is not None  # noqa: S101
    return timer


async def stop(tx: Tx, user_id: UUID, *, seconds: int | None, forced: bool = False) -> Entry:
    """Saves whole minutes, one at least."""
    now = await _mine(tx, user_id, lock=True)
    if now is None:
        raise Problem(409, "no_timer", "No timer is running")
    if seconds is None:
        if now.elapsed > LONG and not forced:
            raise Problem(
                409, "timer_long", "This timer ran for over 10 hours. Say how long you worked",
                started_at=now.started_at, elapsed=now.elapsed,
            )  # fmt: skip
        seconds = min(max(MINUTE, round(now.elapsed / MINUTE) * MINUTE), LONG)
    elif seconds > now.elapsed + MINUTE:
        raise Problem(422, "longer_than_ran", "The timer has not run for that long")
    async with tx.within(now.org_id):
        entry = await entries.add(
            tx, user_id=user_id, project_id=now.project_id, task_id=now.task_id,
            worked_on=now.started_on, seconds=min(seconds, DAY), billable=now.billable,
            note=now.note, forced=forced,
        )  # fmt: skip
    await discard(tx, user_id)
    return entry


async def discard(tx: Tx, user_id: UUID) -> None:
    await tx.run("DELETE FROM time_budget.running_timer WHERE user_id = :me", me=user_id)
