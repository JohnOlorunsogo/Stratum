"""What was in the trash for 30 days goes for good, and from everywhere. Only what someone approved
outlives its project: hours and expenses are records that a firm has to keep."""

from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncEngine

from core.collaboration.activity import ActivityFeed
from core.file.cleaning import erase
from core.file.files import key_of
from core.file.following import FilesOfTasks
from core.kit.db import Database, Module
from core.notification.following import NoticeWriter
from core.time_budget.purging import PurgedProjects
from core.work.trash import empty
from tests.test_comments import say
from tests.test_files import ask, catch_up
from tests.test_money import budget, card, hourly
from tests.test_time import MON, approved, log
from tests.test_work import new_task
from tests.world import Org, World, said

READERS = (FilesOfTasks, ActivityFeed, NoticeWriter, PurgedProjects)


async def left(db: Database, org: Org, module: Module, table: str, project: str) -> int:
    async with db.transaction(module, org_id=org.id) as tx:
        return int(
            await tx.value(
                f"SELECT count(*) FROM {table} WHERE org_id = :org AND project_id = :p",
                org=org.id, p=UUID(project),
            )
        )  # fmt: skip


async def purge(world: World, relay: AsyncEngine, db: Database, org: Org, table: str) -> None:
    """What is in the trash has been there for 31 days."""
    async with db.transaction(Module.WORK, org_id=org.id) as tx:
        await tx.run(
            f"UPDATE work.{table} SET deleted_at = deleted_at - CAST(:by AS interval)"
            " WHERE org_id = :org AND deleted_at IS NOT NULL",
            by=timedelta(days=31), org=org.id,
        )  # fmt: skip
    while await empty(relay, db):
        pass
    # Twice, as an event can come again
    for _ in range(2):
        await catch_up(world, relay, db, *READERS)


async def in_storage(world: World, org: Org, file: dict[str, Any]) -> UUID:
    """Its only version, which is what the storage knows it by."""
    async with world.run.db.transaction(Module.FILE, org_id=org.id) as tx:
        found: UUID = await tx.value(
            "SELECT id FROM file.version WHERE org_id = :org AND file_id = :id",
            org=org.id, id=UUID(file["id"]),
        )  # fmt: skip
        return found


async def test_a_task_goes_with_what_was_said_and_added(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Purged task")
    ann = await world.join(org, project_role="contributor")
    task = await new_task(org, title="Going")
    child = await new_task(org, title="Going along", parent_id=task["id"])
    for about in (task, child):
        await say(org, org.owner, said("About it ", ann), task_id=about["id"])
    await world.file(org, ann, "sketch.txt", b"lines", task_id=child["id"])
    plan = await world.file(org, ann, "plan.txt", b"stays")
    await log(org, ann, task_id=task["id"])
    await catch_up(world, relay_engine, db, *READERS)
    project = org.project["id"]
    comments = await left(db, org, Module.COLLABORATION, "collaboration.comment", project)
    files = await left(db, org, Module.FILE, "file.file", project)
    hours = await left(db, org, Module.TIME_BUDGET, "time_budget.time_entry", project)
    assert await left(db, org, Module.NOTIFICATION, "notification.notice", project) == 2

    await ask(org, org.owner, f"/tasks/{task['id']}", 204, method="DELETE")
    await catch_up(world, relay_engine, db, *READERS)
    # In the trash all of it waits, should the task come back
    assert await left(db, org, Module.COLLABORATION, "collaboration.comment", project) == comments
    await purge(world, relay_engine, db, org, "task")
    assert (
        await left(db, org, Module.COLLABORATION, "collaboration.comment", project) == comments - 2
    )
    assert await left(db, org, Module.FILE, "file.file", project) == files - 1
    assert await left(db, org, Module.NOTIFICATION, "notification.notice", project) == 0
    # The hours stay with the project
    assert await left(db, org, Module.TIME_BUDGET, "time_budget.time_entry", project) == hours
    await ask(org, ann, f"/files/{plan['id']}")
    seen = await ask(org, ann, f"/projects/{project}/activity")
    assert not {task["id"], child["id"]} & {h["about_id"] for h in seen["items"]}


async def test_a_project_leaves_only_what_was_approved(
    world: World, db: Database, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Purged project")
    ann = await world.join(org, project_role="contributor")
    project = org.project["id"]
    other = await ask(
        org, org.owner, "/projects", 201, method="POST", json={"name": "Other", "code": "OTH"}
    )
    await say(org, org.owner, said("In the other ", org.owner), project_id=other["id"])
    await budget(org, amount_minor=100000)
    await card(org, hourly(9000), project_id=project)
    kept = await approved(org, ann)
    await log(org, ann, worked_on="2026-03-10")
    slips = {
        name: await world.file(org, ann, f"{name}.txt", b"30.00", purpose="receipt")
        for name in ("approved", "open", "unused")
    }
    library = await world.file(org, ann, "plan.txt", b"goes")
    await world.scanned()
    for name in ("approved", "open"):
        spent = await ask(
            org, ann, "/expenses", 201, method="POST",
            json={"project_id": project, "spent_on": "2026-03-10", "description": name,
                  "amount_minor": 3000, "currency": "EUR", "receipt_id": slips[name]["id"]},
        )  # fmt: skip
        if name == "approved":
            await ask(
                org, org.owner, f"/expenses/{spent['id']}/approve", method="POST",
                headers={"If-Match": '"1"'},
            )  # fmt: skip
    await catch_up(world, relay_engine, db, *READERS)
    versions = {
        name: await in_storage(world, org, f) for name, f in (slips | {"library": library}).items()
    }
    await ask(org, org.owner, f"/projects/{project}", 204, method="DELETE")
    await purge(world, relay_engine, db, org, "project")

    for module, table, want in (
        (Module.COLLABORATION, "collaboration.comment", 0),
        (Module.COLLABORATION, "collaboration.activity", 0),
        (Module.NOTIFICATION, "notification.notice", 0),
        (Module.NOTIFICATION, "notification.choice", 0),
        (Module.FILE, "file.file", 1),
        (Module.TIME_BUDGET, "time_budget.time_entry", 1),
        (Module.TIME_BUDGET, "time_budget.timesheet", 1),
        (Module.TIME_BUDGET, "time_budget.expense", 1),
        (Module.TIME_BUDGET, "time_budget.budget", 0),
        (Module.TIME_BUDGET, "time_budget.rate_card", 0),
    ):
        assert await left(db, org, module, table, project) == want, table
    assert await left(db, org, Module.COLLABORATION, "collaboration.comment", other["id"]) == 1
    while await erase(relay_engine, world.run):
        pass
    for name, version in versions.items():
        size = await world.run.storage.size(key_of(org.id, version))
        assert (size is not None) == (name == "approved"), name
    # Whoever worked the hours still finds them, with what they were
    seen = await ask(org, ann, f"/weeks/{MON}")
    assert [e["id"] for e in seen["entries"]] == [kept["id"]]
