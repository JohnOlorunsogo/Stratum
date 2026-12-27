"""What happens by the clock: emails, reminders of what is due, and forgetting old notices."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.collaboration.public import still_asked
from core.identity.public import (
    PushAddress,
    drop_push_address,
    mail_address,
    org_name,
    push_addresses,
)
from core.kit.db import Module, Tx
from core.kit.logs import log
from core.kit.runtime import Runtime
from core.notification import notices, service, showing, words
from core.notification.choices import org_of
from core.notification.notices import KEPT, News, Notice, Way
from core.notification.push import Pusher
from core.notification.showing import NoticeView
from core.notification.timing import MORNING, next_time
from core.work.public import due_tasks

_AT_ONCE = 50
_LATER = timedelta(minutes=15)
_PUSH_LATER = timedelta(minutes=1)
_PUSH_TRIES = timedelta(hours=1)
# More at once, as after quiet hours, become one
MOST_PUSHES = 3
# People whose phones are told at the same time
_TOGETHER = 5


async def _whose_time_came(relay_engine: AsyncEngine, way: Way) -> list[tuple[UUID, UUID]]:
    async with relay_engine.begin() as conn:
        found = await conn.execute(
            text(
                f"SELECT org_id, user_id FROM notification.notice WHERE {way}_at <= now()"  # noqa: S608
                f" GROUP BY org_id, user_id ORDER BY min({way}_at) LIMIT :n"
            ),
            {"n": _AT_ONCE},
        )
        return [(r.org_id, r.user_id) for r in found]


async def _worth_it(run: Runtime, org_id: UUID, found: list[NoticeView]) -> list[NoticeView]:
    """What is gone needs no message, and neither does a question somebody answered meanwhile."""
    asked = await still_asked(run, org_id, {n.project_id for n in found if n.what == "asked"})
    return [
        n for n in found
        if any(s.title is not None for s in n.subjects)
        and (n.kind != "client" or n.what != "asked" or not asked.isdisjoint(n.about_ids))
    ]  # fmt: skip


async def send_emails(relay_engine: AsyncEngine, run: Runtime) -> int:
    """One to each person whose time has come, with everything that waits for them."""
    due = await _whose_time_came(relay_engine, "email")
    for org_id, user_id in due:
        async with run.db.transaction(Module.NOTIFICATION, org_id=org_id) as tx:
            await _write_to(tx, run, user_id)
    return len(due)


async def _write_to(tx: Tx, run: Runtime, user_id: UUID) -> None:
    org_id = org_of(tx)
    # Locked while it is sent: what happens meanwhile begins a new notice, and nobody sends twice
    waiting = await notices.waiting(tx, user_id, "email")
    if not waiting:
        return
    result = await _send(run, org_id, user_id, waiting)
    ids = [n.id for n in waiting]
    if result == "later":
        await notices.send_again(tx, ids, "email", datetime.now(UTC) + _LATER)
        return
    await notices.send_again(tx, ids, "email", None)
    if result:
        await tx.run(
            "INSERT INTO notification.delivery (org_id, mail_id, kind, result)"
            " VALUES (:org, :mail, 'notices', :result)",
            org=org_id, mail=ids[0], result=result,
        )  # fmt: skip


async def _send(
    run: Runtime, org_id: UUID, user_id: UUID, waiting: list[Notice]
) -> str | None:  # fmt: skip
    """None when there is nothing to say to them any more."""
    to = await mail_address(run, org_id, user_id)
    if to is None:
        return None
    found = await _worth_it(run, org_id, await showing.views(run, org_id, user_id, waiting))
    if not found:
        return None
    shown = found[: words.MOST_NOTICES]
    mail = words.mail(
        to, org_id, await org_name(run, org_id), shown, len(found) - len(shown)
    )  # fmt: skip
    try:
        await asyncio.to_thread(service.send, mail, str(waiting[0].id))
    except service.REFUSED as e:
        if service.will_pass(e):
            return "later"
        log.warning("email refused", extra={"mail": str(waiting[0].id), "kind": mail.kind})
        return "refused"
    return "sent"


async def send_pushes(relay_engine: AsyncEngine, run: Runtime, pusher: Pusher) -> int:
    due = await _whose_time_came(relay_engine, "push")
    room = asyncio.Semaphore(_TOGETHER)

    async def one(org_id: UUID, user_id: UUID) -> None:
        async with room, run.db.transaction(Module.NOTIFICATION, org_id=org_id) as tx:
            await _push_to(tx, run, user_id, pusher)

    # One slow phone does not hold up everyone else
    async with asyncio.TaskGroup() as all_of_them:
        for org_id, user_id in due:
            all_of_them.create_task(one(org_id, user_id))
    return len(due)


async def _push_to(tx: Tx, run: Runtime, user_id: UUID, pusher: Pusher) -> None:
    org_id, now = org_of(tx), datetime.now(UTC)
    waiting = await notices.waiting(tx, user_id, "push")
    if not waiting:
        return
    ids = [n.id for n in waiting]
    phones = await push_addresses(run, org_id, user_id)
    found = (
        await _worth_it(run, org_id, await showing.views(run, org_id, user_id, waiting))
        if phones else []
    )  # fmt: skip
    if len(found) > MOST_PUSHES:
        pushes = [words.push_of_many(org_id, await org_name(run, org_id), found)]
    else:
        pushes = [words.push(org_id, n) for n in found]

    async def tell(phone: PushAddress) -> bool:
        """False when it has to be tried again."""
        for push in pushes:
            result = await pusher.send(phone, push)
            if result == "gone":
                await drop_push_address(run, phone)
            if result in ("gone", "off", "later"):
                return result != "later"
        return True

    late = not all(await asyncio.gather(*map(tell, phones)))
    # What is an hour old helps nobody, and it is in the app
    fresh = [n.id for n in waiting if n.last_at > now - _PUSH_TRIES] if late else []
    await notices.send_again(tx, ids, "push", None)
    await notices.send_again(tx, fresh, "push", now + _PUSH_LATER)


async def remind(relay_engine: AsyncEngine, run: Runtime) -> int:
    """Tells each person in their morning what is due by tomorrow, and what became late."""
    async with relay_engine.begin() as conn:
        due = (
            await conn.execute(
                text(
                    "SELECT org_id, user_id FROM notification.person WHERE remind_at <= now()"
                    " ORDER BY remind_at LIMIT :n"
                ),
                {"n": _AT_ONCE},
            )
        ).all()
    for org_id, user_id in due:
        async with run.db.transaction(Module.NOTIFICATION, org_id=org_id) as tx:
            await _remind_one(tx, run, user_id, datetime.now(UTC))
    return len(due)


async def _remind_one(tx: Tx, run: Runtime, user_id: UUID, now: datetime) -> None:
    org_id = org_of(tx)
    row = await tx.one(
        "SELECT zone, remind_at FROM notification.person"
        " WHERE org_id = :org AND user_id = :who AND remind_at <= :now FOR UPDATE SKIP LOCKED",
        org=org_id, who=user_id, now=now,
    )  # fmt: skip
    if row is None:
        return
    await tx.run(
        "UPDATE notification.person SET remind_at = :at WHERE org_id = :org AND user_id = :who",
        org=org_id, who=user_id, at=next_time(now, MORNING, row.zone),
    )  # fmt: skip
    if await mail_address(run, org_id, user_id) is None:
        # They left. The row stays, for when they come back
        return
    zone = ZoneInfo(row.zone)
    today = now.astimezone(zone).date()
    # When this job was off for some days, what became late in them counts too
    planned = min(row.remind_at.astimezone(zone).date(), today)
    since = planned - timedelta(days=1)
    for task in await due_tasks(run, org_id, user_id, since, today + timedelta(days=1)):
        if task.due_on == today == planned:
            # They heard of it yesterday
            continue
        await notices.tell(
            tx, [user_id],
            News(
                kind="due", what="late" if task.due_on < today else "soon",
                project_id=task.project_id, about="task", about_id=task.id,
            ),
            actor=None, at=now,
        )  # fmt: skip


async def forget_old(relay_engine: AsyncEngine) -> int:
    async with relay_engine.begin() as conn:
        gone = await conn.execute(
            text("DELETE FROM notification.notice WHERE last_at < now() - CAST(:kept AS interval)"),
            {"kept": KEPT},
        )
    return gone.rowcount
