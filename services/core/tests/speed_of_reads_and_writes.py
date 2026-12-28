"""Reads within 200 ms and writes within 300 ms (95%), in an organization with 50,000 tasks: 2,000
of the person who asks, and 5,000 in their projects that nobody owns. And 100,000 comments.

Not part of the usual run: the other tests beside it would count as well. `make size` runs it."""

import random
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

import httpx
from sqlalchemy import create_engine, text

from core.kit.config import settings
from core.kit.db import Module
from core.work import tasks
from core.work.tasks import Ready
from tests.world import World, said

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
    vocabulary = [f"{pick.choice('bcdfglmprst')}{pick.randbytes(3).hex()}" for _ in range(5_000)]
    for project in projects:
        r = await http.get(f"{path}/projects/{project['id']}")
        statuses = [tasks.Status(**s) for s in r.json()["statuses"]]
        new = [
            Ready(
                id=uuid7(), parent_id=None, title=f"Task {i} {pick.random()}",
                description=said(" ".join(pick.choices(vocabulary, k=60))),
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
    async with world.run.db.transaction(Module.COLLABORATION, org_id=org.id) as tx:
        for project in projects:
            await tx.run(
                "INSERT INTO collaboration.comment"
                " (org_id, project_id, about, about_id, audience, body, author_id)"
                " SELECT :org, :p, 'project', :p, 'internal', jsonb_build_object('type', 'doc',"
                "   'content', jsonb_build_array(jsonb_build_object('type', 'paragraph', 'content',"
                "   jsonb_build_array(jsonb_build_object('type', 'text', 'text', b.said))))), :me"
                " FROM unnest(CAST(:bodies AS text[])) AS b(said)",
                org=org.id, p=UUID(project["id"]), me=org.owner.id,
                bodies=[" ".join(pick.choices(vocabulary, k=25)) for _ in range(4_000)],
            )  # fmt: skip
    card = {"currency": "EUR", "rates": [{"amount_minor": 9_000, "valid_from": "2020-01-01"}]}
    assert (await http.post(f"{path}/rate-cards", json=card)).status_code == 201
    for project in projects:
        r = await http.put(
            f"{path}/projects/{project['id']}/budget",
            json={"kind": "time_and_materials", "currency": "EUR", "amount_minor": 9_000_000},
            headers={"If-Match": '"0"'},
        )
        assert r.status_code == 200, r.text
    async with world.run.db.transaction(Module.TIME_BUDGET, org_id=org.id) as tx:
        await tx.run(
            "INSERT INTO time_budget.time_entry"
            " (org_id, project_id, user_id, worked_on, seconds, billable, created_by)"
            " SELECT :org, p, u, current_date - d, 3600, true, u"
            " FROM unnest(CAST(:ids AS uuid[])) p, unnest(CAST(:people AS uuid[])) u,"
            "   generate_series(1, 200) d",
            org=org.id, ids=[p["id"] for p in projects], people=[org.owner.id, helper.id],
        )  # fmt: skip
    # A real database does this by itself, within a minute
    owner = create_engine(settings().owner_database_url, isolation_level="AUTOCOMMIT")
    with owner.connect() as conn:
        # All that it reads, and tidied too, since both change how it searches. What is left out, it
        # does itself in the middle of what is timed
        conn.execute(
            text(
                "VACUUM (ANALYZE) work.project, work.project_member, work.workflow_status,"
                " work.task, work.change, collaboration.comment, time_budget.time_entry"
            )
        )
    owner.dispose()

    def project() -> str:
        return str(pick.choice(projects)["id"])

    def today() -> str:
        return datetime.now(UTC).date().isoformat()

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
        "a word in tasks": get(lambda: f"{path}/search/tasks", q=lambda: pick.choice(vocabulary)),
        "one in all of them": get(lambda: f"{path}/search/tasks", q=lambda: "ta"),
        "a word in comments": get(
            lambda: f"{path}/search/comments", q=lambda: pick.choice(vocabulary)
        ),
        "two letters in comments": get(lambda: f"{path}/search/comments", q=lambda: "b0"),
        "the dashboard": get(lambda: f"{path}/dashboard", today=today),
        "the trash": get(lambda: f"{path}/projects/{project()}/trash"),
    }  # fmt: skip
    writes: dict[str, Callable[[], Any]] = {
        "a new task": lambda: timed(
            lambda: http.post(f"{path}/tasks", json={"project_id": project(), "title": "New"})
        ),
        "a change": change,
    }
    # Shown after the rest of the page. None of these hours is approved, so each asks for its rate
    later = {"the dashboard's money": get(lambda: f"{path}/dashboard/money", today=today)}
    slow = {}
    for limit, calls in ((200, reads), (300, writes), (1_500, later)):
        for name, call in calls.items():
            took.clear()
            # On new connections, as after each few minutes of use. A used one may have settled on
            # a good plan for the same statement, and would hide a bad one
            await world.run.db.engine.dispose()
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
