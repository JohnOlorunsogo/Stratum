"""What happens by the clock: emails, reminders of what is due, and forgetting old notices."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.collaboration.public import still_asked
from core.identity.public import mail_address, org_name
from core.kit.db import Module, Tx
from core.kit.logs import log
from core.kit.runtime import Runtime
from core.notification import notices, service, showing, words
from core.notification.choices import org_of
from core.notification.notices import KEPT, News, Notice
from core.notification.timing import MORNING, next_time
from core.work.public import due_tasks

_AT_ONCE = 50
_LATER = timedelta(minutes=15)


async def send_emails(relay_engine: AsyncEngine, run: Runtime) -> int:
    """One to each person whose time has come, with everything that waits for them."""
    async with relay_engine.begin() as conn:
        due = (
            await conn.execute(
                text(
                    "SELECT org_id, user_id FROM notification.notice WHERE email_at <= now()"
                    " GROUP BY org_id, user_id ORDER BY min(email_at) LIMIT :n"
                ),
                {"n": _AT_ONCE},
            )
        ).all()
    for org_id, user_id in due:
        async with run.db.transaction(Module.NOTIFICATION, org_id=org_id) as tx:
            await _write_to(tx, run, user_id)
    return len(due)


async def _write_to(tx: Tx, run: Runtime, user_id: UUID) -> None:
    org_id = org_of(tx)
    # Locked while it is sent: what happens meanwhile begins a new notice, and nobody sends twice
    waiting = await notices.to_email(tx, user_id)
    if not waiting:
        return
    result = await _send(run, org_id, user_id, waiting)
    ids = [n.id for n in waiting]
    if result == "later":
        await notices.email_again(tx, ids, datetime.now(UTC) + _LATER)
        return
    await notices.email_again(tx, ids, None)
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
    found = await showing.views(run, org_id, user_id, waiting)
    # What is gone needs no email, and neither does a question that somebody answered meanwhile
    asked = await still_asked(run, org_id, {n.project_id for n in found if n.what == "asked"})
    found = [
        n for n in found
        if any(s.title is not None for s in n.subjects)
        and (n.kind != "client" or n.what != "asked" or not asked.isdisjoint(n.about_ids))
    ]  # fmt: skip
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
