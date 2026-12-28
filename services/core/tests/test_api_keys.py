"""What a program can do with a key, and above all what it cannot."""

from datetime import timedelta
from typing import Any

import httpx
import pytest
from fastapi.routing import APIRoute, iter_route_contexts

from core.identity.api_keys import MOST_KEYS
from core.identity.public import needs_session
from core.kit.db import Module
from tests.test_plans import put, selling, stand_in  # noqa: F401
from tests.test_work import new_task
from tests.world import Org, Person, World, audited, letters


async def make(org: Org, who: Person | None = None, status: int = 201, **more: Any) -> Any:
    body = {"name": "Reports", "days": 30} | more
    r = await (who or org.owner).http.post(f"{org.path}/api-keys", json=body)
    assert r.status_code == status, r.text
    return r.json()


def using(world: World, secret: str) -> httpx.AsyncClient:
    http = world.browser()
    http.headers["Authorization"] = f"Bearer {secret}"
    return http


async def opens(world: World, org: Org, secret: str) -> int:
    r = await using(world, secret).get(f"{org.path}/projects")
    if r.status_code != 200:
        assert r.json()["code"] == "unknown_key"
    return r.status_code


async def test_a_program_reads_and_writes_as_its_person(world: World) -> None:
    org = await world.org("Programs")
    made = await make(org, name="Nightly import", may_write=True)
    http = using(world, made["secret"])
    program = Person(org.owner.id, org.owner.email, http)
    task = await new_task(org, program, title="From a program")
    assert task["owner_id"] == str(org.owner.id)
    r = await http.delete(f"{org.path}/tasks/{task['id']}")
    assert r.status_code == 204, r.text
    # The log names the program, so its person is not taken for it
    [(_, trashed)] = [x for x in await audited(world, org) if x[0] == "task.trashed"]
    assert trashed["data"]["device"] == "API key “Nightly import”"
    [shown] = [k for k in (await org.owner.http.get(f"{org.path}/api-keys")).json()
               if k["id"] == made["key"]["id"]]  # fmt: skip
    assert shown["last_used_at"]
    assert shown["last_ip"]
    assert made["secret"] not in str(shown)
    assert made["secret"].startswith(shown["starts_with"])


async def test_a_key_only_reads_unless_said_otherwise(world: World) -> None:
    org = await world.org("Readers")
    http = using(world, (await make(org))["secret"])
    assert (await http.get(f"{org.path}/projects")).status_code == 200
    r = await http.post(f"{org.path}/projects", json={"name": "No", "code": "NO"})
    assert (r.status_code, r.json()["code"]) == (403, "read_only_key")


async def test_nothing_about_people_access_or_money_opens_to_a_key(world: World) -> None:
    """Every endpoint that asks for a session, so one that is added later is tried too."""
    org = await world.org("Closed doors")
    http = using(world, (await make(org, may_write=True))["secret"])
    tried = set()
    for route in iter_route_contexts(world.app.routes):
        of = route.original_route
        if not isinstance(of, APIRoute) or not needs_session(of):
            continue
        path = (route.path or "").replace("{org_id}", str(org.id))
        for name in ("project_id", "user_id", "key_id", "method_id", "session_id"):
            path = path.replace(f"{{{name}}}", str(org.owner.id))
        for method in route.methods or ():
            r = await http.request(method, path)
            # Before anything is said about what was sent
            assert (r.status_code, r.json()["code"]) in {
                (403, "not_with_a_key"), (422, "invalid_request"),
            }, (method, path, r.text)  # fmt: skip
            tried.add(of.operation_id)
    assert tried >= {
        "createApiKey", "listApiKeys", "changeMember", "invite", "transferOwnership",
        "startPayment", "resetSignIn", "setPassword", "listSessions",
        "inviteClient", "takeProjectAccess",
    }  # fmt: skip


async def test_what_a_key_reaches_of_the_organization_itself(world: World) -> None:
    """Named one by one, so that whatever is added later is decided on purpose."""
    open_ones = {
        str(route.original_route.operation_id)
        for route in iter_route_contexts(world.app.routes)
        if isinstance(route.original_route, APIRoute)
        and "{org_id}" in (route.path or "")
        and not needs_session(route.original_route)
        and {"organization", "plan", "exports"} & set(route.original_route.tags)
    }
    assert open_ones == {
        "getOrganization", "listMembers", "listPeople", "listInvitations", "listDomains",
        "listJoinRequests", "listTeams", "createTeam", "changeTeam", "removeTeam", "listPictures",
    }  # fmt: skip


async def test_the_description_says_where_a_key_works(world: World) -> None:
    # Without signing in: whoever writes a program reads it first
    paths = (await world.browser().get("/v1/openapi.json")).json()["paths"]
    tasks, keys = paths["/v1/orgs/{org_id}/tasks"], paths["/v1/orgs/{org_id}/api-keys"]
    assert tasks["post"]["security"] == [{"key": []}]
    assert keys["post"]["x-person-only"]
    assert "security" not in keys["post"]
    assert paths["/v1/me"]["get"]["x-person-only"]


async def test_a_key_opens_one_organization(world: World) -> None:
    org, other = await world.org("Here"), await world.org("There")
    await world.add(other, org.owner)
    secret = (await make(org))["secret"]
    assert await opens(world, org, secret) == 200
    assert await opens(world, other, secret) == 401
    assert (await using(world, secret).get("/v1/me")).json()["code"] == "not_with_a_key"


async def test_a_key_ends(world: World) -> None:
    org = await world.org("Endings")
    early, late, taken = [(await make(org)) for _ in range(3)]
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run(
            "UPDATE identity.api_key SET created_at = now() - interval '2 days',"
            " expires_at = now() - interval '1 second' WHERE id = CAST(:id AS uuid)",
            id=early["key"]["id"],
        )
    assert await opens(world, org, early["secret"]) == 401
    path = f"{org.path}/api-keys/{taken['key']['id']}"
    assert (await org.member.http.delete(path)).status_code == 404
    admin = await world.join(org, "administrator")
    assert (await admin.http.delete(path)).status_code == 204
    assert (await admin.http.delete(path)).status_code == 404
    assert await opens(world, org, taken["secret"]) == 401
    assert await opens(world, org, late["secret"]) == 200


async def test_a_key_goes_with_its_person(world: World) -> None:
    org = await world.org("Leavers")
    who = org.member
    secret = (await make(org, who))["secret"]
    assert await opens(world, org, secret) == 200
    r = await org.owner.http.delete(f"{org.path}/members/{who.id}")
    assert r.status_code == 204, r.text
    assert await opens(world, org, secret) == 401
    # And does not come back with them
    await world.add(org, who)
    assert await opens(world, org, secret) == 401


async def test_a_reset_account_takes_its_keys_along(world: World) -> None:
    from core.identity import accounts
    from core.identity.sessions import act_as

    org = await world.org("Resets keys")
    secret = (await make(org, org.member))["secret"]
    async with world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        await act_as(tx, org.member.id)
        await accounts.forget_methods(tx, org.member.id)
    assert await opens(world, org, secret) == 401


async def test_who_sees_and_makes_keys(world: World) -> None:
    org = await world.org("Keyholders")
    mine = await make(org, org.member, name="Mine")
    seen = (await org.member.http.get(f"{org.path}/api-keys")).json()
    assert [k["name"] for k in seen] == ["Mine"]
    assert mine["key"]["id"] in {
        k["id"] for k in (await org.owner.http.get(f"{org.path}/api-keys")).json()
    }
    guest = await world.join(org, "guest")
    await make(org, guest, status=404)
    await make(org, status=422, days=366)
    await make(org, status=422, days=0)
    [letter] = [x for x in await letters(world, org.member.email) if x.kind == "api_key_created"]
    assert mine["secret"] not in letter.text


async def test_there_is_an_end_to_how_many(world: World) -> None:
    org = await world.org("Collectors")
    for _ in range(MOST_KEYS):
        await make(org, org.member)
    assert (await make(org, org.member, status=409))["code"] == "too_many_keys"


@pytest.mark.usefixtures("selling")
async def test_after_the_plan_a_key_reads_and_can_be_ended(world: World) -> None:
    org = await world.org("Run out")
    made = await make(org, may_write=True)
    await put(world.run.db, org, "trial", timedelta(days=-1))
    assert await opens(world, org, made["secret"]) == 200
    r = await using(world, made["secret"]).post(f"{org.path}/projects", json={"name": "No"})
    assert (r.status_code, r.json()["code"]) == (402, "plan_ended")
    await make(org, status=402)
    r = await org.owner.http.delete(f"{org.path}/api-keys/{made['key']['id']}")
    assert r.status_code == 204
