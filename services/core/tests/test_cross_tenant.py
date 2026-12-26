"""Every endpoint, called by someone from Alpha with Beta's identifiers (SEC-1).

A new endpoint without a case here fails `test_every_endpoint_is_covered`.
"""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts

from core.kit.config import settings
from tests.world import Org, World

# Endpoints outside any organization, each with the reason it is safe
NOT_TENANT = {
    "POST /v1/auth/dev-sign-in": "no organization yet",
    "POST /v1/auth/sign-out": "ends only the caller's session",
    "GET /v1/me": "covered by test_me_lists_only_own_organizations",
    "POST /internal/realtime/authorize": "covered by test_listening_to_another_organization",
    "GET /health": "holds no data",
}

Call = dict[str, Any]
# Given the organization whose records to name, the call to make under /v1/orgs/{org_id}.
# None: the endpoint names no record, so only the organization in the path can be foreign.
CASES: dict[str, Callable[[Org], Call] | None] = {
    "GET /members": None,
    "GET /projects": None,
    "POST /projects": None,
    "GET /projects/{project_id}": lambda o: {"path": f"/projects/{o.project['id']}"},
    "GET /tasks": lambda o: {"path": "/tasks", "params": {"project_id": o.project["id"]}},
    "POST /tasks": lambda o: {
        "path": "/tasks",
        "json": {"project_id": o.project["id"], "title": "Intruder"},
    },
    "GET /tasks/{task_id}": lambda o: {"path": f"/tasks/{o.task['id']}"},
    "PATCH /tasks/{task_id}": lambda o: {
        "path": f"/tasks/{o.task['id']}",
        "json": {"title": "Changed by an intruder"},
        "headers": {"If-Match": '"1"'},
    },
}
PLAIN: dict[str, Call] = {"POST /projects": {"json": {"name": "Intruder", "code": "BAD"}}}
ORG = "/v1/orgs/{org_id}"


def endpoints(app: FastAPI) -> set[str]:
    return {
        f"{method} {route.path}"
        for route in iter_route_contexts(app.routes)
        if isinstance(route.original_route, APIRoute)
        for method in route.methods or ()
    }


def test_every_endpoint_is_covered(world: World) -> None:
    covered = set(NOT_TENANT) | {f"{c.split()[0]} {ORG}{c.split()[1]}" for c in CASES}
    assert endpoints(world.app) == covered


async def send(world: World, case: str, call: Call, path_org: Org) -> int:
    method, template = case.split()
    path = call.pop("path", template)
    r = await world.a.owner.http.request(method, path_org.path + path, **call)
    assert str(world.b.task["title"]) not in r.text or r.status_code == 404
    return r.status_code


@pytest.mark.parametrize("case", CASES)
async def test_another_organization_in_the_path(world: World, case: str) -> None:
    build = CASES[case]
    call = build(world.b) if build else dict(PLAIN.get(case, {}))
    assert await send(world, case, call, world.b) == 404


@pytest.mark.parametrize("case", [c for c, build in CASES.items() if build])
async def test_own_organization_with_anothers_record(world: World, case: str) -> None:
    build = CASES[case]
    assert build
    assert await send(world, case, build(world.b), world.a) == 404


@pytest.mark.parametrize("case", CASES)
async def test_the_same_calls_work_for_the_owner(world: World, case: str) -> None:
    """Without this, a broken endpoint that always answers 404 would look safe."""
    fresh = await world.org("Gamma")
    method, template = case.split()
    build = CASES[case]
    call = build(fresh) if build else dict(PLAIN.get(case, {}))
    path = call.pop("path", template)
    r = await fresh.owner.http.request(method, fresh.path + path, **call)
    assert r.status_code in (200, 201), r.text


async def test_nothing_changed_in_the_other_organization(world: World) -> None:
    r = await world.b.owner.http.get(f"{world.b.path}/tasks/{world.b.task['id']}")
    assert r.json() == world.b.task


async def test_me_lists_only_own_organizations(world: World) -> None:
    r = await world.a.owner.http.get("/v1/me")
    assert [o["id"] for o in r.json()["organizations"]] == [str(world.a.id)]


async def test_listening_to_another_organization(world: World) -> None:
    async def ask(org: Org, project: Org, secret: str = settings().realtime_secret) -> int:
        r = await world.a.owner.http.post(
            "/internal/realtime/authorize",
            headers={"X-Realtime-Secret": secret},
            json={
                "session": world.a.owner.http.cookies["session"],
                "org_id": str(org.id),
                "project_id": project.project["id"],
            },
        )
        return r.status_code

    assert await ask(world.a, world.a) == 200
    assert await ask(world.b, world.b) == 404
    assert await ask(world.a, world.b) == 404
    assert await ask(world.a, world.a, secret="guess") == 401
