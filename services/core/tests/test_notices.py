"""NTF-2 and 3: who hears of what, once, where and when they want."""

import smtplib
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid7

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity.public import Mail
from core.kit.db import Database, Module
from core.kit.events import Relay
from core.notification import following, jobs, notices, service
from core.notification.following import NoticeWriter
from tests.test_comments import say
from tests.test_work import change, new_task
from tests.world import Org, Person, World, said


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[Mail]:
    box: list[Mail] = []
    monkeypatch.setattr(service, "send", lambda mail, _: box.append(mail))
    return box


@pytest.fixture
async def follow(world: World, db: Database, relay_engine: AsyncEngine) -> Any:
    async def run() -> None:
        while await Relay(relay_engine).run_once():
            pass
        reader = NoticeWriter(relay_engine, db)
        reader.runtime = world.run
        reader.retries = ()  # type: ignore[misc]
        while await reader.run_once():
            pass
        assert await reader.replay_held() == (0, 0)

    return run


async def told(org: Org, who: Person, **where: Any) -> list[Any]:
    r = await who.http.get(f"{org.path}/notifications", params=where)
    assert r.status_code == 200, r.text
    items: list[Any] = r.json()["items"]
    return items


async def unread(org: Org, who: Person) -> int:
    r = await who.http.get(f"{org.path}/notifications/unread-count")
    assert r.status_code == 200, r.text
    count: int = r.json()["count"]
    return count


async def read(org: Org, who: Person, **what: Any) -> None:
    r = await who.http.post(f"{org.path}/notifications/read", json=what)
    assert r.status_code == 204, r.text


async def prefer(org: Org, who: Person, want: int = 200, **what: Any) -> Any:
    now = (await who.http.get(f"{org.path}/notification-preferences")).json()
    r = await who.http.patch(
        f"{org.path}/notification-preferences", json=what,
        headers={"If-Match": f'"{now["version"]}"'},
    )  # fmt: skip
    assert r.status_code == want, r.text
    return r.json()


async def soon(db: Database, org: Org, ago: timedelta = timedelta(minutes=6)) -> None:
    """As if that much time had passed."""
    async with db.transaction(Module.NOTIFICATION, org_id=org.id) as tx:
        await tx.run(
            "UPDATE notification.notice SET first_at = first_at - :ago, last_at = last_at - :ago,"
            " email_at = email_at - :ago",
            ago=ago,
        )


async def changed(org: Org, who: Person, task: Any, version: int, **fields: Any) -> Any:
    r = await change(org, who, task, version, **fields)
    assert r.status_code == 200, r.text
    return r.json()


def kinds(items: list[Any]) -> list[tuple[str, int]]:
    return [(n["kind"], n["count"]) for n in items]


async def test_being_given_tasks_is_one_notice(world: World, follow: Any) -> None:
    org = await world.org("Given")
    ann = await world.join(org, project_role="contributor")
    for title in ("One", "Two", "Three"):
        await new_task(org, org.owner, title=title, owner_id=str(ann.id))
    mine = await new_task(org, ann, title="Mine", owner_id=str(ann.id))
    await follow()
    [n] = await told(org, ann)
    assert (n["kind"], n["count"], n["actors"]) == ("assigned", 3, ["Given-owner"])
    assert [s["title"] for s in n["subjects"]] == ["One", "Two", "Three"]
    assert mine["id"] not in n["about_ids"]
    assert await unread(org, ann) == 1
    # Nobody hears of what they did themself
    assert await told(org, org.owner) == []


async def test_after_five_minutes_a_new_one_begins(world: World, db: Database, follow: Any) -> None:
    org = await world.org("Later")
    ann = await world.join(org, project_role="contributor")
    await new_task(org, org.owner, title="One", owner_id=str(ann.id))
    await follow()
    await soon(db, org)
    await new_task(org, org.owner, title="Two", owner_id=str(ann.id))
    await follow()
    assert kinds(await told(org, ann)) == [("assigned", 1), ("assigned", 1)]


async def test_changes_to_a_task(world: World, follow: Any) -> None:
    org = await world.org("Changes")
    ann = await world.join(org, project_role="contributor")
    task = await new_task(org, org.owner, title="Paint", owner_id=str(ann.id))
    await follow()
    await read(org, ann, about_id=task["id"])
    assert await unread(org, ann) == 0
    done = next(s for s in org.project["statuses"] if s["category"] == "done")
    task = await changed(org, org.owner, task, task["version"], due_on="2026-12-01")
    task = await changed(org, org.owner, task, task["version"], due_on="2026-12-02")
    task = await changed(org, org.owner, task, task["version"], status_id=done["id"])
    # Not worth a notice
    await changed(org, org.owner, task, task["version"], title="Paint it")
    await follow()
    found = await told(org, ann, unread=True)
    assert {(n["kind"], n["what"], n["count"]) for n in found} == {
        ("status", "", 1),
        ("due", "moved", 1),
    }
    [status] = [n for n in found if n["kind"] == "status"]
    assert status["subjects"][0]["status"] == done["name"]


async def test_comments(world: World, follow: Any) -> None:
    org = await world.org("Talk")
    ann = await world.join(org, project_role="contributor")
    bob = await world.join(org, project_role="contributor")
    task = await new_task(org, org.owner, title="Paint", owner_id=str(ann.id))
    await follow()
    await read(org, ann, about_id=task["id"])
    first = (await say(org, bob, said("Which one, ", org.owner, "?"), task_id=task["id"]))[
        "comment"
    ]
    reply = (await say(org, org.owner, said("Matte"), reply_to=first["id"]))["comment"]
    await follow()
    [n] = await told(org, ann, unread=True)
    # Both spoke of the same task within five minutes
    assert (n["kind"], n["count"], len(n["actors"]), n["comment_id"]) == (
        "commented", 1, 2, reply["id"],
    )  # fmt: skip
    assert [(n["kind"], n["comment_id"]) for n in await told(org, org.owner)] == [
        ("mentioned", first["id"])
    ]
    assert kinds(await told(org, bob)) == [("commented", 1)]


async def test_time_for_approval(world: World, follow: Any) -> None:
    org = await world.org("Hours")
    ann = await world.join(org, project_role="contributor")
    body = {"project_id": org.project["id"], "worked_on": "2026-03-10", "seconds": 3600}
    assert (await ann.http.post(f"{org.path}/time-entries", json=body)).status_code == 201
    r = await ann.http.post(f"{org.path}/weeks/2026-03-09/submit")
    assert r.status_code == 200, r.text
    await follow()
    [n] = [n for n in await told(org, org.owner) if n["kind"] == "approval"]
    assert (n["what"], n["subjects"][0]["week_on"]) == ("submitted", "2026-03-09")
    sheet = n["about_ids"][0]
    now = (await org.owner.http.get(f"{org.path}/timesheets/{sheet}")).json()
    r = await org.owner.http.post(
        f"{org.path}/timesheets/{sheet}/approve", headers={"If-Match": f'"{now["version"]}"'}
    )
    assert r.status_code == 200, r.text
    await follow()
    [n] = await told(org, ann)
    assert (n["kind"], n["what"], n["subjects"][0]["person"]) == (
        "approval", "approved", "contributor",
    )  # fmt: skip


async def test_leaving_a_project_takes_its_notices(
    world: World, db: Database, relay_engine: AsyncEngine, follow: Any, sent: list[Mail]
) -> None:
    org = await world.org("Gone")
    ann = await world.join(org, project_role="contributor")
    await new_task(org, org.owner, title="Hidden task", owner_id=str(ann.id))
    await follow()
    assert await unread(org, ann) == 1
    r = await org.owner.http.delete(f"{org.path}/projects/{org.project['id']}/members/{ann.id}")
    assert r.status_code == 204, r.text
    assert await told(org, ann) == []
    assert await unread(org, ann) == 0
    await soon(db, org)
    while await jobs.send_emails(relay_engine, world.run):
        pass
    assert [m for m in sent if "Hidden" in m.text] == []


async def test_nobody_reads_anothers_notices(world: World, follow: Any) -> None:
    org = await world.org("Own")
    ann = await world.join(org, project_role="contributor")
    await new_task(org, org.owner, title="One", owner_id=str(ann.id))
    await follow()
    [n] = await told(org, ann)
    await read(org, org.owner, ids=[n["id"]])
    await read(org, org.owner, until=datetime.now(UTC).isoformat())
    assert await unread(org, ann) == 1
    await read(org, ann, until=n["last_at"])
    assert await unread(org, ann) == 0
    for wrong in ({}, {"ids": [], "about_id": n["id"]}, {"until": "2026-01-01T00:00:00"}):
        r = await ann.http.post(f"{org.path}/notifications/read", json=wrong)
        assert r.status_code == 422


async def test_pages(world: World, db: Database) -> None:
    org = await world.org("Pages")
    at = datetime.now(UTC)
    async with db.transaction(Module.NOTIFICATION, org_id=org.id) as tx:
        for i in range(5):
            await notices.tell(
                tx, [org.owner.id],
                notices.News(kind="commented", project_id=org.project["id"], about="task",
                             about_id=uuid7()),
                actor=None, at=at - timedelta(minutes=i),
            )  # fmt: skip
    seen, cursor = [], None
    while True:
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = (await org.owner.http.get(f"{org.path}/notifications", params=params)).json()
        seen += [n["id"] for n in page["items"]]
        if not (cursor := page["next_cursor"]):
            break
    assert len(seen) == len(set(seen)) == 5


async def test_choices(world: World, follow: Any) -> None:
    org = await world.org("Choices")
    ann = await world.join(org, project_role="contributor")
    task = await new_task(org, org.owner, title="Paint", owner_id=str(ann.id))
    off = {"app": False, "email": False}
    now = await prefer(org, ann, kinds={"commented": off}, zone="Asia/Tokyo")
    assert (now["zone"], now["kinds"]["commented"], now["kinds"]["assigned"]["app"]) == (
        "Asia/Tokyo", off, True,
    )  # fmt: skip
    await say(org, org.owner, said("Unheard"), task_id=task["id"])
    await follow()
    assert kinds(await told(org, ann)) == [("assigned", 1)]
    # For one project it can differ
    path = f"{org.path}/notification-preferences/projects/{org.project['id']}"
    body = {"commented": {"app": True, "email": False}, "assigned": off}
    now = (await ann.http.put(path, json=body)).json()
    assert [(p["name"], p["kinds"]["commented"]["app"]) for p in now["projects"]] == [
        ("Website", True)
    ]
    await say(org, org.owner, said("Heard"), task_id=task["id"])
    await new_task(org, org.owner, title="Quietly", owner_id=str(ann.id))
    await follow()
    assert kinds(await told(org, ann)) == [("commented", 1), ("assigned", 1)]
    assert (await ann.http.delete(path)).status_code == 204
    assert (await ann.http.get(f"{org.path}/notification-preferences")).json()["projects"] == []


async def test_what_cannot_be_chosen(world: World) -> None:
    org = await world.org("Wrong")
    ann = org.owner
    for wrong in (
        {"zone": "Mars/Base"}, {"quiet_from": "20:00"}, {"quiet_from": "20:00", "quiet_to": None},
        {"quiet_from": "20:00", "quiet_to": "20:00"}, {"digest_at": "08:00:30"},
        {"kinds": {"gossip": {"app": True, "email": True}}},
    ):  # fmt: skip
        await prefer(org, ann, 422, **wrong)
    now = await prefer(org, ann, quiet_from="20:00", quiet_to="07:00", digest_at="08:00")
    assert now["quiet_from"] == "20:00:00"
    r = await ann.http.patch(
        f"{org.path}/notification-preferences", json={"digest_at": None},
        headers={"If-Match": '"0"'},
    )  # fmt: skip
    assert (r.status_code, r.json()["current"]["version"]) == (412, now["version"])
    now = await prefer(org, ann, quiet_from=None, quiet_to=None)
    assert (now["quiet_from"], now["digest_at"]) == (None, "08:00:00")


async def emails(world: World, relay_engine: AsyncEngine, sent: list[Mail], who: Person) -> Any:
    sent.clear()
    while await jobs.send_emails(relay_engine, world.run):
        pass
    return [m for m in sent if m.to == who.email]


async def test_an_email_holds_all_that_waits(
    world: World, db: Database, relay_engine: AsyncEngine, follow: Any, sent: list[Mail]
) -> None:
    org = await world.org("Mail")
    ann = await world.join(org, project_role="contributor")
    one = await new_task(org, org.owner, title="<b>One</b>", owner_id=str(ann.id))
    await say(org, org.owner, said("Secret words for ", ann), task_id=one["id"])
    await follow()
    # Not before five minutes are over
    assert await emails(world, relay_engine, sent, ann) == []
    await soon(db, org)
    [mail] = await emails(world, relay_engine, sent, ann)
    assert mail.subject == "2 updates in Mail"
    assert "Mail-owner gave you “<b>One</b>”" in mail.text
    assert f"?task={one['id']}&comment=" in mail.text
    assert "<b>" not in mail.html
    # Neither what was said nor any hours leave by email
    assert "Secret words" not in mail.text + mail.html
    assert await emails(world, relay_engine, sent, ann) == []


async def test_no_email_of_what_was_read(
    world: World, db: Database, relay_engine: AsyncEngine, follow: Any, sent: list[Mail]
) -> None:
    org = await world.org("Read")
    ann = await world.join(org, project_role="contributor")
    task = await new_task(org, org.owner, title="One", owner_id=str(ann.id))
    await follow()
    await read(org, ann, about_id=task["id"])
    await soon(db, org)
    assert await emails(world, relay_engine, sent, ann) == []


async def test_a_digest_waits_for_its_time(
    world: World, db: Database, relay_engine: AsyncEngine, follow: Any, sent: list[Mail]
) -> None:
    org = await world.org("Digest")
    ann = await world.join(org, project_role="contributor")
    await new_task(org, org.owner, title="One", owner_id=str(ann.id))
    await follow()
    at = (datetime.now(UTC) - timedelta(minutes=1)).strftime("%H:%M")
    # Also for what waited before they chose it
    await prefer(org, ann, digest_at=at)
    await soon(db, org)
    assert await emails(world, relay_engine, sent, ann) == []
    await soon(db, org, timedelta(hours=24))
    assert len(await emails(world, relay_engine, sent, ann)) == 1


async def test_a_refused_address_holds_nobody_up(
    world: World, db: Database, relay_engine: AsyncEngine, follow: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    org = await world.org("Refused")
    ann = await world.join(org, project_role="contributor")
    bob = await world.join(org, project_role="contributor")
    codes = {ann.email: 450, bob.email: 550}
    tried: list[str] = []

    def send(mail: Mail, _: str) -> None:
        tried.append(mail.to)
        if mail.to in codes:
            raise smtplib.SMTPRecipientsRefused({mail.to: (codes[mail.to], b"no")})

    monkeypatch.setattr(service, "send", send)
    for who in (ann, bob):
        await new_task(org, org.owner, title="One", owner_id=str(who.id))
    await follow()
    await soon(db, org)
    while await jobs.send_emails(relay_engine, world.run):
        pass
    assert sorted(t for t in tried if t in codes) == sorted(codes)
    # "Later" is tried again, "never" is not
    codes.pop(ann.email)
    await soon(db, org, timedelta(minutes=16))
    while await jobs.send_emails(relay_engine, world.run):
        pass
    assert (tried.count(ann.email), tried.count(bob.email)) == (2, 1)
    async with db.transaction(Module.NOTIFICATION, org_id=org.id) as tx:
        rows = await tx.all("SELECT result FROM notification.delivery ORDER BY id")
    assert [r.result for r in rows] == ["refused", "sent"]


async def morning(world: World, db: Database, engine: AsyncEngine, org: Org, days: int = 0) -> None:
    """It comes now, planned for so many days ago."""
    async with db.transaction(Module.NOTIFICATION, org_id=org.id) as tx:
        await tx.run(
            "UPDATE notification.person SET remind_at = now() - :late",
            late=timedelta(days=days, seconds=1),
        )
    while await jobs.remind(engine, world.run):
        pass


async def test_reminders(
    world: World, db: Database, relay_engine: AsyncEngine, follow: Any
) -> None:  # fmt: skip
    org = await world.org("Due")
    ann = await world.join(org, project_role="contributor")
    today = datetime.now(UTC).date()

    async def due(title: str, day: date, **more: Any) -> Any:
        return await new_task(
            org, org.owner, title=title, due_on=day.isoformat(),
            **({"owner_id": str(ann.id)} | more),
        )  # fmt: skip

    day = timedelta(days=1)
    await due("Tomorrow", today + day)
    await due("Helping", today + day, owner_id=str(org.owner.id), contributor_ids=[str(ann.id)])
    await due("Today", today)
    await due("Late", today - day)
    await due("Long late", today - 4 * day)
    await due("Next week", today + 7 * day)
    done = next(s for s in org.project["statuses"] if s["category"] == "done")
    await due("Finished", today - day, status_id=done["id"])
    await follow()
    await read(org, ann, until=datetime.now(UTC).isoformat())

    async def reminded() -> dict[str, list[str]]:
        found = {
            n["what"]: sorted(s["title"] for s in n["subjects"])
            for n in await told(org, ann, unread=True)
        }
        await read(org, ann, until=datetime.now(UTC).isoformat())
        return found

    await morning(world, db, relay_engine, org)
    assert await reminded() == {"soon": ["Helping", "Tomorrow"], "late": ["Late"]}
    # Once a day
    while await jobs.remind(relay_engine, world.run):
        pass
    assert await reminded() == {}
    # What was missed while nothing ran is made up for
    await morning(world, db, relay_engine, org, days=3)
    assert await reminded() == {
        "soon": ["Helping", "Today", "Tomorrow"], "late": ["Late", "Long late"],
    }  # fmt: skip


async def test_nobody_is_told_of_the_distant_past(
    world: World, follow: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await world.org("Past")
    ann = await world.join(org, project_role="contributor")
    await new_task(org, org.owner, title="One", owner_id=str(ann.id))
    monkeypatch.setattr(following, "NEWS", timedelta(0))
    await follow()
    assert await told(org, ann) == []


async def test_old_notices_go(
    world: World, db: Database, relay_engine: AsyncEngine, follow: Any
) -> None:
    org = await world.org("Old")
    ann = await world.join(org, project_role="contributor")
    await new_task(org, org.owner, title="One", owner_id=str(ann.id))
    await follow()
    await soon(db, org, timedelta(days=89))
    await jobs.forget_old(relay_engine)
    assert len(await told(org, ann)) == 1
    await soon(db, org, timedelta(days=2))
    await jobs.forget_old(relay_engine)
    assert await told(org, ann) == []
