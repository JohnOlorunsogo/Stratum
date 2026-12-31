"""One organization goes back to an earlier moment, and nothing of another moves (AVL-6)."""

import subprocess
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid7

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from core import restoring
from core.kit.config import settings
from core.kit.db import Module
from core.restoring import KEPT, SCHEMAS, restore
from core.work import members
from core.work.leaving import Leavers
from tests.conftest import WORKER
from tests.test_audit import catch_up
from tests.test_closing import close
from tests.world import Org, World, audited, letters

COMPOSE = Path(__file__).parents[3] / "infra/compose/compose.yaml"
# One for each process, because the tests may run in several at once
ASIDE = f"aside_of_tests_{WORKER}"


def shell(script: str) -> None:
    subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE), "exec", "-T", "postgres", "sh", "-ec", script],
        check=True, stdin=subprocess.DEVNULL, capture_output=True,
    )  # fmt: skip


@pytest.fixture
async def aside() -> AsyncIterator[str]:
    """Where the copy goes. Hosted it comes from the backup, here from the database itself."""
    yield f"postgresql://postgres:dev_superuser@127.0.0.1:54329/{ASIDE}"
    shell(f"dropdb -U postgres --if-exists --force {ASIDE}")


def copy_now() -> None:
    name = urlsplit(settings().database_url).path[1:]
    shell(
        f"dropdb -U postgres --if-exists --force {ASIDE}; createdb -U postgres {ASIDE};"
        f"pg_dump -U postgres -Fc {name} | pg_restore -U postgres --exit-on-error -d {ASIDE}"
    )


def live(url: str) -> str:
    return url.replace(ASIDE, urlsplit(settings().database_url).path[1:])


async def rows(engine: AsyncEngine, org: Org) -> dict[str, list[str]]:
    """All that an organization has of its work, table by table."""
    async with engine.connect() as conn:
        tables = await conn.execute(
            text(
                "SELECT n.nspname || '.' || c.relname FROM pg_class c"
                " JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = ANY(:schemas)"
                " JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'org_id'"
                " WHERE c.relkind IN ('r', 'p') AND NOT c.relispartition"
            ),
            {"schemas": list(SCHEMAS)},
        )
        found = {}
        for (name,) in tables.all():
            all_ = await conn.execute(
                text(f"SELECT t::text FROM {name} t WHERE org_id = :org ORDER BY 1"),
                {"org": org.id},
            )
            found[name] = [r[0] for r in all_]
        return found


async def proposed(world: World, org: Org) -> None:
    async with world.run.db.transaction(Module.AI, org_id=org.id) as tx:
        asked = uuid7()
        await tx.run(
            "INSERT INTO ai.run (org_id, id, feature, project_id, asker_id, ended_at, how)"
            " VALUES (:org, :id, 'try_out', :project, :by, now(), 'done')",
            org=org.id, id=asked, project=org.project["id"], by=org.owner.id,
        )  # fmt: skip
        await tx.run(
            "INSERT INTO ai.proposal (org_id, id, run_id, draft, facts)"
            " VALUES (:org, :id, :run, '[]', '{}')",
            org=org.id, id=uuid7(), run=asked,
        )  # fmt: skip


async def test_back_to_a_moment(world: World, aside: str, relay_engine: AsyncEngine) -> None:
    org, other = await world.org("Regret"), await world.org("Bystander")
    stays, leaves = (
        await world.join(org, "member", "contributor"),
        await world.join(org, "member", "contributor"),
    )
    http = org.owner.http
    task = org.task["id"]
    await http.post(f"{org.path}/comments", json={"task_id": task, "body": "Said before"})
    before_file = await world.file(org, org.owner, "kept.txt", b"kept")
    leaving = await http.post(
        f"{org.path}/tasks",
        json={"project_id": org.project["id"], "title": "Theirs", "owner_id": str(leaves.id)},
    )
    assert leaving.status_code == 201, leaving.text
    await catch_up(world, relay_engine)
    everything = create_async_engine(live(aside).replace("postgresql:", "postgresql+psycopg:"))
    at, was = datetime.now(UTC), await rows(everything, org)
    copy_now()

    # A bad afternoon, in which AI drafts something about it
    for o in (org, other):
        await proposed(world, o)
    r = await http.patch(
        f"{org.path}/tasks/{task}", json={"title": "Ruined"}, headers={"If-Match": '"1"'}
    )
    assert r.status_code == 200, r.text
    assert (await http.delete(f"{org.path}/files/{before_file['id']}")).status_code == 204
    made = await http.post(f"{org.path}/projects", json={"name": "Never was", "code": "NEV"})
    late_file = await world.file(org, org.owner, "late.txt", b"late")
    assert (await http.delete(f"{org.path}/members/{leaves.id}")).status_code == 204
    await other.owner.http.post(f"{other.path}/comments", json={"task_id": other.task["id"],
                                                               "body": "Said after"})  # fmt: skip
    await catch_up(world, relay_engine)
    theirs = await rows(everything, other)

    counts, files = await restore(world.run, org.id, at, aside, live(aside), settle=0)

    now = await rows(everything, org)
    for name in was.keys() - KEPT:
        assert now[name] == was[name], name
        assert counts[name] == len(was[name])
    assert await rows(everything, other) == theirs
    # What AI proposed is about work that may be gone, and nobody can use it any more
    async with everything.connect() as conn:
        found = await conn.execute(
            text("SELECT org_id, state, draft FROM ai.proposal WHERE org_id = ANY(:o)"),
            {"o": [org.id, other.id]},
        )
        assert {r.org_id: (r.state, r.draft) for r in found} == {
            org.id: ("ended", None), other.id: ("open", []),
        }  # fmt: skip
    # What the storage has: the old file is safe again, the new one goes
    doomed = " ".join(now["file.doomed"])
    assert before_file["latest"]["id"] not in doomed
    assert late_file["latest"]["id"] in doomed

    assert f"{org.id}/{before_file['latest']['id']}" in files
    # Open again, with the permissions of then
    found = (await http.get(f"{org.path}/tasks/{task}")).json()
    assert found["title"] == org.task["title"]
    assert (await stays.http.get(f"{org.path}/tasks/{task}")).status_code == 200
    assert (await http.get(f"{org.path}/projects/{made.json()['id']}")).status_code == 404
    # Whoever was removed since stays out, and does not own their old task
    await catch_up(world, relay_engine)
    leavers = Leavers(relay_engine, world.run.db)
    leavers.runtime = world.run
    while await leavers.run_once():
        pass
    assert (await leaves.http.get(f"{org.path}/tasks/{task}")).status_code == 404
    assert (await http.get(f"{org.path}/tasks/{leaving.json()['id']}")).json()["owner_id"] is None
    async with world.run.db.transaction(Module.WORK, org_id=org.id) as tx:
        assert not await tx.value(
            "SELECT count(*) FROM work.project_member WHERE org_id = :o AND principal_id = :w",
            o=org.id, w=leaves.id,
        )  # fmt: skip
    log = dict(await audited(world, org))
    assert log["organization.restored"]["data"]["detail"]["by"] == "support"
    # Nothing was written over in what tells who did what
    assert "member.removed" in log
    said = [x.text for x in await letters(world, org.owner.email)]
    assert any("restoring your organization's work" in s for s in said)
    await everything.dispose()


async def test_nobody_gets_back_what_they_lost_since(
    world: World, aside: str, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Access")
    off, less, left = [await world.join(org, "member", "manager") for _ in range(3)]
    http, project = org.owner.http, f"{org.path}/projects/{org.project['id']}"
    made = await http.post(
        f"{org.path}/projects", json={"name": "Open", "code": "OPN", "visibility": "organization"}
    )
    assert made.status_code == 201, made.text
    open_one = f"{org.path}/projects/{made.json()['id']}"
    await catch_up(world, relay_engine)
    at = datetime.now(UTC)
    copy_now()

    async with world.run.db.transaction(Module.WORK, org_id=org.id, user_id=org.owner.id) as tx:
        p = UUID(org.project["id"])
        await members.remove(tx, world.run.authz, p, off.id)
        await tx.run(
            "UPDATE work.project_member SET role = 'viewer'"
            " WHERE org_id = :o AND principal_id = :w",
            o=org.id, w=less.id,
        )  # fmt: skip
        await tx.run("UPDATE work.project SET visibility = 'private' WHERE org_id = :o", o=org.id)
    assert (await http.delete(f"{org.path}/members/{left.id}")).status_code == 204
    leavers = Leavers(relay_engine, world.run.db)
    leavers.runtime = world.run
    await catch_up(world, relay_engine)
    while await leavers.run_once():
        pass
    await world.add(org, left, "member")
    await restore(world.run, org.id, at, aside, live(aside), settle=0)
    await catch_up(world, relay_engine)
    while await leavers.run_once():
        pass

    for who in (off, left):
        assert (await who.http.get(project)).status_code == 404
        assert (await who.http.get(open_one)).status_code == 404
    r = await less.http.get(project)
    assert r.status_code == 200
    r = await less.http.post(
        f"{org.path}/tasks", json={"project_id": org.project["id"], "title": "Mine again"}
    )
    assert r.status_code == 403, r.text
    assert (await http.get(open_one)).json()["visibility"] == "private"


async def test_a_failed_attempt_opens_it_again(
    world: World, aside: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await world.org("Half way")
    copy_now()

    async def breaks(*_: object) -> None:
        raise RuntimeError("the connection broke")

    monkeypatch.setattr(restoring, "_nothing_dangles", breaks)
    with pytest.raises(RuntimeError, match="broke"):
        await restore(world.run, org.id, datetime.now(UTC), aside, live(aside), settle=0)
    found = await org.owner.http.get(f"{org.path}/tasks/{org.task['id']}")
    assert found.status_code == 200, found.text


async def test_only_what_is_open(world: World, aside: str) -> None:
    org = await world.org("Shut")
    assert (await close(org)).is_success
    copy_now()
    with pytest.raises(SystemExit, match="no such organization"):
        await restore(world.run, org.id, datetime.now(UTC), aside, live(aside), settle=0)
