"""Reads within 200 ms and writes within 300 ms (95%), in an organization with 50,000 tasks: 2,000
of the person who asks, and 5,000 in their projects that nobody owns.

Not part of the usual run: the other tests beside it would count as well. `make size` runs it."""

import random
import time
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID, uuid7

import httpx
from sqlalchemy import create_engine, text

from core.kit.config import settings
from core.kit.db import Module
from core.work import tasks
from core.work.tasks import Ready
from tests.world import World

PROJECTS, EACH, ROUNDS = 25, 2_000, 40


async def test_50_000_tasks(world: World) -> None:
    org = await world.org("Fifty thousand")
    http, path = org.owner.http, org.path
    helper = await world.join(org, project_role="contributor")
    ids: list[UUID] = []
    projects = [org.project]
    for n in range(1, PROJECTS):
        body = {"name": f"Project {n}", "code": f"P{n}", "visibility": "organization"}
        projects.append((await http.post(f"{path}/projects", json=body)).json())
    pick = random.Random(1)
    for project in projects:
        r = await http.get(f"{path}/projects/{project['id']}")
        statuses = [tasks.Status(**s) for s in r.json()["statuses"]]
        new = [
            Ready(
                id=uuid7(), parent_id=None, title=f"Task {i} {pick.random()}", description=None,
                status=pick.choice(statuses), priority=pick.randrange(4),
                owner_id=pick.choices([org.owner.id, helper.id, None], [4, 86, 10])[0],
                contributor_ids=[], label_ids=[], start_on=None, due_on=None, estimate_secs=None,
                custom={},
            )
            for i in range(EACH)
        ]  # fmt: skip
        ids += [t.id for t in new]
        async with world.run.db.transaction(Module.WORK, org_id=org.id, user_id=org.owner.id) as tx:
            await tasks.create_many(tx, UUID(project["id"]), new)
    assert len(ids) == 50_000
    # A real database does this by itself, within a minute
    owner = create_engine(settings().owner_database_url, isolation_level="AUTOCOMMIT")
    with owner.connect() as conn:
        conn.execute(text("ANALYZE work.task, work.change"))
    owner.dispose()

    def project() -> str:
        return str(pick.choice(projects)["id"])

    def task() -> str:
        return f"{path}/tasks/{pick.choice(ids)}"

    async def change() -> httpx.Response:
        at = task()
        version = (await http.get(at)).json()["version"]
        body = {"title": f"New {pick.random()}", "priority": 1}
        return await timed(lambda: http.patch(at, json=body, headers={"If-Match": f'"{version}"'}))

    took: list[float] = []

    async def timed(call: Callable[[], Awaitable[httpx.Response]]) -> httpx.Response:
        start = time.perf_counter()
        r = await call()
        took.append((time.perf_counter() - start) * 1000)
        return r

    def get(at: Callable[[], str], **params: Callable[[], Any]) -> Callable[[], Any]:
        return lambda: timed(lambda: http.get(at(), params={k: v() for k, v in params.items()}))

    reads: dict[str, Callable[[], Any]] = {
        "a page of tasks": get(lambda: f"{path}/tasks", project_id=project),
        "one task": get(task),
        "its history": get(lambda: f"{task()}/history"),
        "a project": get(lambda: f"{path}/projects/{project()}"),
        "the projects": get(lambda: f"{path}/projects"),
        "my work": get(lambda: f"{path}/my-work"),
        "what needs an owner": get(lambda: f"{path}/my-work", needs_owner=lambda: True),
        "a filter": get(
            lambda: f"{path}/matching-tasks", project_id=project, today=lambda: "2026-03-09",
            q=lambda: f"Task {pick.randrange(EACH)}", sort=lambda: "-priority",
        ),
        "the trash": get(lambda: f"{path}/projects/{project()}/trash"),
    }  # fmt: skip
    writes: dict[str, Callable[[], Any]] = {
        "a new task": lambda: timed(
            lambda: http.post(f"{path}/tasks", json={"project_id": project(), "title": "New"})
        ),
        "a change": change,
    }
    slow = {}
    for limit, calls in ((200, reads), (300, writes)):
        for name, call in calls.items():
            took.clear()
            for _ in range(ROUNDS):
                r = await call()
                assert r.status_code in (200, 201), (name, r.text)
            worst = sorted(took)[int(ROUNDS * 0.95) - 1]
            middle, most = sorted(took)[ROUNDS // 2], max(took)
            print(
                f"{name}: median {middle:.0f} ms, 95% {worst:.0f} ms, first {took[0]:.0f} ms,"
                f" most {most:.0f} ms"
            )
            if worst > limit:
                slow[name] = round(worst)
    assert not slow, slow
