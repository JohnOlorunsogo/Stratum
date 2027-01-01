"""TSK-10: every change is recorded with who, when, old value and new value."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from core.kit.config import settings
from core.kit.db import Module
from core.kit.runtime import Runtime
from tests.test_work import change, new_task
from tests.world import World, direct


async def test_who_when_old_and_new(world: World) -> None:
    org = world.a
    manager = await world.join(org, project_role="manager")
    task = await new_task(org, title="Before")
    done = next(s for s in org.project["statuses"] if s["category"] == "done")
    first = org.project["statuses"][0]
    await change(org, manager, task, 1, title="After", due_on="2027-03-04")
    await change(org, org.owner, task, 2, status_id=done["id"])
    r = await org.owner.http.get(f"{org.path}/tasks/{task['id']}/history")
    seen = [(c["actor_id"], c["field"], c["before"], c["after"]) for c in r.json()["items"]]
    assert seen[0] == (str(org.owner.id), "status_id", first, done)
    assert sorted(seen[1:3]) == [
        (str(manager.id), "due_on", None, "2027-03-04"),
        (str(manager.id), "title", "Before", "After"),
    ]
    assert seen[3:] == [(str(org.owner.id), "created", None, None)]
    page = await org.owner.http.get(f"{org.path}/tasks/{task['id']}/history", params={"limit": 2})
    rest = await org.owner.http.get(
        f"{org.path}/tasks/{task['id']}/history", params={"cursor": page.json()["next_cursor"]}
    )
    assert page.json()["items"] + rest.json()["items"] == r.json()["items"]


async def test_a_refused_change_leaves_no_trace(world: World) -> None:
    org = world.a
    task = await new_task(org)
    assert (await change(org, org.owner, task, 7, title="Late")).status_code == 412
    r = await org.owner.http.get(f"{org.path}/tasks/{task['id']}/history")
    assert [c["field"] for c in r.json()["items"]] == ["created"]


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE work.change SET field = 'x'",
        "DELETE FROM work.change",
        f"SELECT * FROM work.change_{datetime.now(UTC):%Y_%m}",
        "SELECT work.prepare_change_months(1)",
    ],
)
async def test_the_application_cannot_alter_it(world: World, sql: str) -> None:
    run: Runtime = world.run
    with pytest.raises(ProgrammingError, match="permission denied"):
        async with run.db.transaction(Module.WORK, org_id=world.a.id) as tx:
            await tx.run(sql)


def test_the_next_months_are_ready() -> None:
    with direct(settings().relay_database_url).begin() as conn:
        # How many are missing depends on the month in which this database was made
        conn.execute(text("SELECT work.prepare_change_months(14)"))
        assert conn.scalar(text("SELECT work.prepare_change_months(14)")) == 0
        last = "to_char(now() AT TIME ZONE 'UTC' + interval '14 months', 'YYYY_MM')"
        assert conn.scalar(text(f"SELECT to_regclass('work.change_' || {last}) IS NOT NULL"))
