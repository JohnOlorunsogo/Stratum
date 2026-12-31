"""AI runs only where operators, the organization and its plan all allow it."""

import ast
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

from core import ai_worker
from core.ai.gate import WithAi, ensure_on
from core.ai.public import is_on
from core.identity.public import InOrg
from core.kit.config import settings
from core.kit.db import Database, Module
from tests.test_plans import put, selling, stand_in  # noqa: F401
from tests.world import Org, Person, World, audited

LetIn = Callable[..., Awaitable[None]]


def _stop(*let_in: Org, stopped: bool = True) -> None:
    with create_engine(settings().owner_database_url).begin() as conn:
        conn.execute(
            text("UPDATE ai.stop SET stopped = :s, let_in = CAST(:o AS uuid[])"),
            {"s": stopped, "o": [o.id for o in let_in]},
        )


@pytest.fixture(autouse=True)
async def _stopped_again() -> AsyncIterator[None]:
    yield
    _stop()


async def switch(
    org: Org, version: int, on: bool, want: int = 200, who: Person | None = None
) -> Any:
    r = await (who or org.owner).http.patch(
        f"{org.path}/ai/setting", json={"on": on}, headers={"If-Match": f'"{version}"'}
    )
    assert r.status_code == want, r.text
    return r.json()


async def look(org: Org, want: int = 200, who: Person | None = None) -> Any:
    r = await (who or org.owner).http.get(f"{org.path}/ai/setting")
    assert r.status_code == want, r.text
    return r.json()


# --- the three that have to agree ---------------------------------------------


async def test_it_is_off_and_stopped_at_first(world: World) -> None:
    org = await world.org("New here")
    now = await look(org)
    assert (now["on"], now["stopped"], now["in_plan"], now["version"]) == (False, True, True, 0)
    # Nobody can switch on what operators have not opened, but the switch itself is there
    assert (await switch(org, 0, True, 409))["code"] == "ai_stopped"
    assert (await switch(org, 0, False))["version"] == 0
    assert not await is_on(world.run, org.id)


async def test_only_those_that_were_let_in(world: World) -> None:
    org, other = await world.org("Let in"), await world.org("Left out")
    _stop(org)
    assert (await switch(org, 0, True))["on"] is True
    await switch(other, 0, True, 409)
    assert await is_on(world.run, org.id)
    assert not await is_on(world.run, other.id)
    # Stopped again: at once, and what they chose is still there
    _stop()
    assert not await is_on(world.run, org.id)
    assert (await look(org))["on"] is True
    _stop(stopped=False)
    assert await is_on(world.run, org.id)
    # Open to everyone, but this one never switched it on
    assert not await is_on(world.run, other.id)


async def test_without_the_row_it_is_stopped(world: World) -> None:
    org = await world.org("Careful")
    _stop(org)
    await switch(org, 0, True)
    owner = create_engine(settings().owner_database_url)
    with owner.begin() as conn:
        conn.execute(text("DELETE FROM ai.stop"))
    try:
        assert not await is_on(world.run, org.id)
    finally:
        with owner.begin() as conn:
            conn.execute(text("INSERT INTO ai.stop (stopped) VALUES (true)"))


async def test_the_plan(world: World, db: Database, selling: None) -> None:  # noqa: F811
    org = await world.org("Plans")
    _stop(org)
    for plan in ("trial", "business", "enterprise"):
        await put(db, org, plan, timedelta(days=9))  # type: ignore[arg-type]
        version = (await switch(org, (await look(org))["version"], True))["version"]
        assert await is_on(world.run, org.id), plan
    # A smaller plan, or none any more. It stays switched on, and nothing runs
    await put(db, org, "team")
    assert not await is_on(world.run, org.id)
    assert (await look(org))["in_plan"] is False
    await put(db, org, "business", timedelta(seconds=-1))
    assert not await is_on(world.run, org.id)
    # Off works even then, and on does not
    version = (await switch(org, version, False))["version"]
    assert (await switch(org, version, True, 402))["code"] == "plan_ended"
    await put(db, org, "team")
    refused = await switch(org, version, True, 402)
    assert (refused["code"], refused["feature"]) == ("not_in_plan", "ai")


async def test_the_plan_page_mentions_it_only_once_it_is_open(
    world: World,
    selling: None,  # noqa: F811
) -> None:
    org = await world.org("Curious")

    async def said() -> list[bool]:
        plan = (await org.owner.http.get(f"{org.path}/plan")).json()
        offers = (await org.owner.http.get(f"{org.path}/plan/offers")).json()
        return ["ai" in x["features"] for x in (plan, *offers)]

    assert await said() == [False, False, False]
    _stop(org)
    # In the trial and Business, not in Team
    assert await said() == [True, False, True]


# --- the switch ---------------------------------------------------------------


async def test_who_may_switch_it(world: World) -> None:
    org = await world.org("Keys")
    _stop(org)
    admin = await world.join(org, "administrator")
    guest = await world.join(org, "guest", "client")
    for who in (org.member, guest):
        await look(org, 404, who)
        await switch(org, 0, True, 404, who)
    assert (await switch(org, 0, True, 200, admin))["version"] == 1
    async with world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        await tx.run(
            "UPDATE identity.session SET confirmed_at = now() - interval '11 minutes'"
            " WHERE id = :id", id=admin.session_id,
        )  # fmt: skip
    assert (await switch(org, 1, False, 403, admin))["code"] == "confirm_sign_in"
    await look(org, 200, admin)


async def test_a_change_is_written_down_once(world: World) -> None:
    org = await world.org("Switches")
    _stop(org)
    on = await switch(org, 0, True)
    assert on["changed_at"]
    # Someone who still had the old one open
    assert (await switch(org, 0, False, 412))["current"]["on"] is True
    # Nothing new, so nothing is written
    assert (await switch(org, 1, True))["version"] == 1
    assert (await switch(org, 1, False))["version"] == 2
    told = [
        (action, e["data"]["target_kind"])
        for action, e in await audited(world, org)
        if action.startswith("ai.")
    ]
    assert told == [("ai.switched_on", "organization"), ("ai.switched_off", "organization")]


async def test_ai_cannot_open_itself(db: Database) -> None:
    for statement in (
        "UPDATE ai.stop SET stopped = false",
        "INSERT INTO ai.stop (stopped) VALUES (false)",
        "DELETE FROM ai.stop",
    ):
        with pytest.raises(ProgrammingError, match="permission denied"):
            async with db.transaction(Module.AI, org_id=None) as tx:
                await tx.run(statement)


# --- nothing forgets to ask -----------------------------------------------------

# They show or change the switch itself, or take a key away, so they work while it is off
# or look at, stop or delete what there was
WHILE_OFF = {
    "getAiSetting", "changeAiSetting", "listAiConnections", "removeAiConnection",
    "getAiUsage", "deleteAiRecords", "getAiRun", "stopAiRun",
}  # fmt: skip


def _asks(d: Dependant) -> bool:
    return d.call is ensure_on or any(map(_asks, d.dependencies))


def forgetful(routes: Iterable[Any]) -> set[str]:
    """Endpoints of AI that never ask whether it is on."""
    found = set()
    for route in iter_route_contexts(routes):  # type: ignore[arg-type]
        of = route.original_route
        if isinstance(of, APIRoute) and "/ai/" in f"{route.path}/" and not _asks(of.dependant):
            found.add(str(of.operation_id))
    return found


def test_every_endpoint_asks_whether_it_is_on(world: World) -> None:
    assert forgetful(world.app.routes) == WHILE_OFF


def test_one_that_forgets_would_be_found() -> None:
    router = APIRouter(prefix="/v1/orgs/{org_id}/ai")

    @router.post("/good", operation_id="good")
    async def good(org: WithAi) -> None: ...

    @router.post("/bad", operation_id="bad")
    async def bad(org: InOrg) -> None: ...

    app = FastAPI()
    app.include_router(router)
    assert forgetful(app.routes) == {"bad"}


async def test_an_endpoint_that_asks_answers_that_it_is_off(world: World) -> None:
    path = "/v1/orgs/{org_id}/ai/try-out"

    async def tried(org: WithAi) -> str:
        return str(org.org_id)

    world.app.add_api_route(path, tried, operation_id="tryOut")
    try:
        org = await world.org("Trying AI")
        here = path.replace("{org_id}", str(org.id))
        r = await org.owner.http.get(here)
        assert (r.status_code, r.json()["code"]) == (409, "ai_off")
        _stop(org)
        assert (await org.owner.http.get(here)).status_code == 409
        await switch(org, 0, True)
        assert (await org.owner.http.get(here)).json() == str(org.id)
        # Outsiders learn nothing
        assert (await world.b.owner.http.get(here)).status_code == 404
    finally:
        world.app.router.routes[:] = [
            r for r in world.app.router.routes if getattr(r, "path", None) != path
        ]


def test_every_job_of_the_worker_is_known() -> None:
    """A new one must ask `is_on` for each organization before it does anything for it. Show that
    with a test here, and then add its name."""
    source = Path(ai_worker.__file__).read_text()
    # One list of them all, so that none is started elsewhere
    assert source.count("forever(") == 1
    names = [
        n.elts[0].value
        for n in ast.walk(ast.parse(source))
        if isinstance(n, ast.Tuple) and isinstance(n.elts[0], ast.Constant)
    ]
    assert names == [
        # test_what_ends_a_request and test_what_waited_is_checked_again in test_ai_runs.py
        *(f"AI requests {n}" for n in range(1, 9)),
        # Only deletes
        "old AI requests",
        # Each question asks: test_off_ends_a_test in test_ai_probing.py
        "model tests 1", "model tests 2", "model tests 3", "model tests 4",
        # test_what_is_due there
        "models to test",
        # Only deletes
        "old model tests",
    ]  # fmt: skip
