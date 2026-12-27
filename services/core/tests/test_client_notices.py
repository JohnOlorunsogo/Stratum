"""Clients hear of what is meant for them, the team hears of what clients say, and neither hears
what belongs to the other."""

from typing import Any

from core.identity.public import Mail
from core.kit.db import Database
from core.notification import jobs
from tests.test_approvals import answer, client, wanted
from tests.test_comments import say
from tests.test_files import ask
from tests.test_notices import prefer, soon, told, unread
from tests.test_work import change, new_task
from tests.world import World, said


def short(found: list[Any]) -> list[tuple[str, str, Any]]:
    return [(n["kind"], n["what"], n["subjects"][0]["title"]) for n in found]


async def test_from_question_to_decision(
    world: World,
    db: Database,
    follow: Any,
    sent: list[Mail],
    relay_engine: Any,
) -> None:
    org = await world.org("Asking")
    kim, lee = await client(world, org, "Kim"), await client(world, org, "Lee")
    boss = await world.join(org, project_role="lead")
    file = await world.file(org, boss, "Plan.txt", b"1")
    await world.scanned()
    asked = await wanted(org, who=boss, file_id=file["id"], file_version=1)
    await world.file(org, boss, "SECRET plan.txt", b"2", file_id=file["id"])
    await world.scanned()
    await follow()
    [notice] = await told(org, kim)
    # Under the name of the version they were given, whatever the team called a newer one
    assert short([notice]) == [("client", "asked", "Plan.txt")]
    assert (notice["portal"], notice["project_code"], notice["actors"]) == (True, "", ["lead"])
    assert await unread(org, kim) == 1
    assert "client" not in [n["kind"] for n in await told(org, boss)]
    await soon(db, org)
    while await jobs.send_emails(relay_engine, world.run):
        pass
    # The mailbox holds what other organizations were due, too
    letters = {m.to: m for m in sent if "to approve" in m.subject}
    assert letters.keys() >= {kim.email, lee.email}
    assert boss.email not in letters
    mail = letters[kim.email]
    assert mail.subject == "lead asks you to approve “Plan.txt”"
    assert f"/o/{org.id}/portal/{org.project['id']}?file={file['id']}" in mail.text
    await answer(org, kim, asked, "changes_requested", reason="Too SECRET for an email")
    await follow()
    for who in (boss, org.owner):
        got = await told(org, who)
        assert ("client", "changes_requested", "SECRET plan.txt") in short(got)
        assert got[0]["actors"] == ["Kim"]
    sent.clear()
    await soon(db, org)
    while await jobs.send_emails(relay_engine, world.run):
        pass
    words = next(m for m in sent if m.to == boss.email)
    assert "Kim asked for changes to “SECRET plan.txt”" in words.text
    assert f"/p/{org.project['id']}/client" in words.text
    assert "Too SECRET" not in words.text


async def test_no_email_about_what_was_answered(
    world: World,
    db: Database,
    follow: Any,
    sent: list[Mail],
    relay_engine: Any,
) -> None:
    org = await world.org("Answered")
    kim = await client(world, org, "Kim")
    lee = await client(world, org, "Lee")
    mark = await new_task(org, title="Launch", milestone=True)
    asked = await wanted(org, task_id=mark["id"])
    await follow()
    await answer(org, kim, asked, "approved")
    await soon(db, org)
    while await jobs.send_emails(relay_engine, world.run):
        pass
    assert not {kim.email, lee.email} & {m.to for m in sent}


async def test_their_turn(world: World, follow: Any) -> None:
    org = await world.org("Turn")
    kim = await client(world, org, "Kim")
    task = await new_task(org, title="Send us the logo")
    r = await change(org, org.owner, task, 1, client_visible=True)
    await follow()
    assert await told(org, kim) == [], "sharing by itself asks nothing of anyone"
    r = await change(org, org.owner, task, 2, waits_for_client=True)
    assert r.status_code == 200, r.text
    await follow()
    assert short(await told(org, kim)) == [("client", "waiting", "Send us the logo")]
    # The name is gone with the task, once it is not theirs to see
    await change(org, org.owner, task, 3, client_visible=False)
    assert short(await told(org, kim)) == [("client", "waiting", None)]


async def test_talk_on_both_sides(world: World, follow: Any) -> None:
    org = await world.org("Both sides")
    kim = await client(world, org, "Kim")
    boss = await world.join(org, project_role="lead")
    viewer = await world.join(org, project_role="viewer")
    task = await new_task(org, title="Paths")
    await change(org, org.owner, task, 1, client_visible=True)
    await say(org, boss, said("Between us"), task_id=task["id"])
    await follow()
    assert await told(org, kim) == []
    await say(org, boss, said("Hello ", kim), task_id=task["id"], audience="client")
    await follow()
    assert short(await told(org, kim)) == [("mentioned", "", "Paths")]
    path = f"/portal/projects/{org.project['id']}/comments"
    body = {"task_id": task["id"], "body": said("And now?")}
    await ask(org, kim, path, 201, method="POST", json=body)
    await follow()
    for who, hears in ((boss, True), (org.owner, True), (viewer, False)):
        got = [n for n in await told(org, who) if "Kim" in n["actors"]]
        assert short(got) == ([("commented", "", "Paths")] if hears else [])


async def test_nothing_about_what_they_cannot_see(world: World, follow: Any) -> None:
    """Written for them, but on a task that is not shown to them yet."""
    org = await world.org("Not yet")
    kim = await client(world, org, "Kim")
    task = await new_task(org, title="Secret")
    await say(org, org.owner, said("Later"), task_id=task["id"], audience="client")
    await follow()
    assert await told(org, kim) == []


async def test_what_clients_usually_get(world: World) -> None:
    org = await world.org("Usual")
    kim = await client(world, org, "Kim")
    r = await kim.http.get(f"{org.path}/notification-preferences")
    assert r.json()["kinds"]["commented"] == {"app": True, "email": True, "push": True}
    r = await org.owner.http.get(f"{org.path}/notification-preferences")
    assert r.json()["kinds"]["commented"] == {"app": True, "email": False, "push": False}
    # The browser saves the time zone by itself, which changes nothing about it
    saved = await prefer(org, kim, zone="Europe/Oslo")
    assert saved["kinds"]["commented"] == {"app": True, "email": True, "push": True}
