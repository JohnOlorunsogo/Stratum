"""CLI-2: clients join as guests, on the projects they are invited to and nowhere else."""

from typing import Any
from uuid import uuid7

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from core.kit.config import settings
from core.kit.db import Database, Module
from core.kit.events import Relay
from core.work.grants import ProjectGrants
from core.work.guests import GuestPlaces
from tests.test_joining import dns, verified
from tests.test_sign_in import passkey_for
from tests.world import Org, Person, World, audited, letters, newest

__all__ = ["dns"]


@pytest.fixture
async def settle(world: World, db: Database, relay_engine: AsyncEngine) -> Any:
    async def run() -> None:
        while await Relay(relay_engine).run_once():
            pass
        places, grants = GuestPlaces(relay_engine, db), ProjectGrants(relay_engine, db)
        places.runtime, grants.authz = world.run, world.run.authz
        for reader in (places, grants):
            while await reader.run_once():
                pass
            assert await reader.replay_held() == (0, 0)

    return run


async def on_project(org: Org, by: Person | None = None, want: int = 200, **call: Any) -> Any:
    """Who the clients are. With an email, invites one."""
    path = f"{org.path}/projects/{call.pop('project', org.project)['id']}/clients"
    http = (by or org.owner).http
    r = await (http.post(path, json=call) if call else http.get(path))
    assert r.status_code == want, r.text
    return r.json()


async def test_a_client_comes_to_one_project(world: World, settle: Any) -> None:
    org, email = await world.org("Welcoming"), f"{uuid7()}@client.test"
    seen = await on_project(org, email=email.upper())
    assert [i["email"] for i in seen["invitations"]] == [email]
    letter = await newest(world, email, "guest_invitation")
    assert "Welcoming-owner invited you to follow a project that Welcoming runs" in letter.text
    assert "Website" not in letter.text, "names of projects are for those who came"
    http = world.browser()
    r = await http.post("/v1/auth/invitation", json={"token": letter.token})
    assert (r.json()["next"], r.json()["organization"]) == ("new", "Welcoming")
    assert (await passkey_for(http, r.json()["flow"])).status_code == 200
    [there] = (await http.get("/v1/me")).json()["organizations"]
    assert (there["name"], there["role"]) == ("Welcoming", "guest")
    await settle()
    seen = await on_project(org)
    assert (len(seen["people"]), seen["invitations"]) == (1, [])
    who = seen["people"][0]["user_id"]
    # Nothing of what the team does, and not who is in it
    project = f"/projects/{org.project['id']}"
    for path in ("/members", "/clients", project, f"{project}/members", f"/tasks/{org.task['id']}"):
        assert (await http.get(org.path + path)).status_code == 404, path
    assert (await http.get(f"{org.path}/projects")).status_code == 404
    details = [e["data"]["detail"] for a, e in await audited(world, org)
               if a == "project.members_changed"]  # fmt: skip
    assert {"person": who, "role": "client"} in details


async def test_a_guest_needs_no_second_invitation(world: World, settle: Any) -> None:
    org = await world.org("Twice")
    guest = await world.join(org, "guest")
    seen = await on_project(org, email=guest.email)
    assert [p["user_id"] for p in seen["people"]] == [str(guest.id)]
    assert seen["invitations"] == []
    letter = await newest(world, guest.email, "guest_added")
    assert f"/portal/{org.project['id']}" in letter.text
    # Asking twice changes nothing
    seen = await on_project(org, email=guest.email)
    assert len(seen["people"]) == 1
    path = f"{org.path}/projects/{org.project['id']}/members/{guest.id}"
    assert (await org.owner.http.delete(path)).status_code == 204
    assert (await on_project(org))["people"] == []


async def test_two_leads_invite_one_person(world: World, settle: Any) -> None:
    org, who = await world.org("Two leads"), await world.person()
    ann = await world.join(org)
    r = await ann.http.post(f"{org.path}/projects", json={"name": "Second", "code": "SEC"})
    second = r.json()
    await on_project(org, email=who.email)
    await on_project(org, ann, email=who.email, project=second)
    assert len(await letters(world, who.email)) == 2
    # One takes theirs back. The other one stands
    [open_] = (await on_project(org))["invitations"]
    path = f"{org.path}/projects/{org.project['id']}/clients/invitations/{open_['id']}"
    assert (await ann.http.delete(path)).status_code == 404
    assert (await org.owner.http.delete(path)).status_code == 204
    assert (await org.owner.http.delete(path)).status_code == 404
    assert (await who.http.post(f"/v1/me/join/{org.id}")).json() == []
    await settle()
    assert (await on_project(org))["people"] == []
    seen = await on_project(org, ann, project=second)
    assert [p["user_id"] for p in seen["people"]] == [str(who.id)]


async def test_an_invitation_ends_with_who_sent_it(world: World, settle: Any) -> None:
    org, who, other = await world.org("Sender left"), await world.person(), await world.person()
    ann = await world.join(org, project_role="lead")
    await on_project(org, ann, email=who.email)
    await on_project(org, ann, email=other.email)
    await on_project(org, email=other.email)
    r = await org.owner.http.delete(f"{org.path}/members/{ann.id}")
    assert r.status_code == 204
    assert [i["email"] for i in (await on_project(org))["invitations"]] == [other.email]
    assert (await who.http.post(f"/v1/me/join/{org.id}")).status_code == 404
    assert (await other.http.post(f"/v1/me/join/{org.id}")).status_code == 200


async def test_clients_and_staff_stay_apart(world: World) -> None:
    org = await world.org("Apart")
    ann, invited = await world.join(org), await world.person()
    assert (await on_project(org, want=409, email=ann.email))["code"] == "works_here"
    r = await org.owner.http.post(f"{org.path}/invitations", json={"email": invited.email})
    assert r.status_code == 201
    refused = await on_project(org, want=409, email=invited.email)
    assert refused["code"] == "invited_to_work_here"
    guest = await world.join(org, "guest")
    members = f"{org.path}/projects/{org.project['id']}/members"
    r = await org.owner.http.post(members, json={"id": str(guest.id), "role": "viewer"})
    assert (r.status_code, r.json()["code"]) == (422, "guest")
    await on_project(org, email=guest.email)
    r = await org.owner.http.patch(
        f"{members}/{guest.id}", json={"role": "contributor"}, headers={"If-Match": '"1"'}
    )
    assert (r.status_code, r.json()["code"]) == (422, "guest")


async def test_contacts_are_suggested(world: World) -> None:
    org = await world.org("Contacts")
    path = f"{org.path}/projects/{org.project['id']}"
    now = (await org.owner.http.get(path)).json()
    r = await org.owner.http.patch(
        path, json={"client_id": org.client["id"]}, headers={"If-Match": f'"{now["version"]}"'}
    )
    assert r.status_code == 200, r.text
    contact = {"name": "Secret Contact", "email": "contact@client.test"}
    assert (await on_project(org))["suggested"] == [contact]
    email = f"{uuid7()}@client.test"
    r = await org.owner.http.patch(
        f"{org.path}/clients/{org.client['id']}",
        json={"contacts": [{"name": "Kim", "email": email}]}, headers={"If-Match": '"1"'},
    )  # fmt: skip
    assert r.status_code == 200, r.text
    seen = await on_project(org, email=email)
    assert seen["suggested"] == []


@pytest.mark.parametrize("role", ["viewer", "contributor", "manager", "lead"])
async def test_a_guest_works_nowhere_whatever_their_role(world: World, role: str) -> None:
    """Should one ever get such a role, by whatever way, it opens nothing."""
    org = await world.org("Gate")
    guest = await world.join(org, "guest", role)
    project = org.project["id"]
    for path in (
        "", "/members", "/projects", f"/projects/{project}", f"/tasks/{org.task['id']}",
        f"/tasks?project_id={project}", "/my-work", "/search/tasks?q=first", "/timer",
        "/exports/billing", "/recent-activity",
    ):  # fmt: skip
        assert (await guest.http.get(org.path + path)).status_code == 404, path
    r = await guest.http.post(f"{org.path}/tasks", json={"project_id": project, "title": "Mine"})
    assert r.status_code == 404
    r = await guest.http.post(
        "/internal/realtime/authorize",
        json={"access": guest.http.cookies["access"], "org_id": str(org.id), "project_id": project},
        headers={"X-Realtime-Secret": settings().realtime_secret},
    )
    assert r.status_code == 404
    for path in ("/portal/projects", "/notifications", "/notification-preferences"):
        assert (await guest.http.get(org.path + path)).status_code == 200, path
    assert (await guest.http.delete(f"{org.path}/members/{guest.id}")).status_code == 204


async def test_a_new_project_takes_no_guests(world: World) -> None:
    org = await world.org("Roles")
    guest, ann = await world.join(org, "guest"), await world.join(org)
    [starter, *_] = (await org.owner.http.get(f"{org.path}/starters")).json()
    role = starter["outline"]["roles"][0]["key"]

    async def start(who: Person, code: str) -> Any:
        body = {
            "name": code, "code": code, "starter": starter["key"],
            "people": [{"key": role, "user_id": str(who.id)}],
        }  # fmt: skip
        return await org.owner.http.post(f"{org.path}/projects", json=body)

    r = await start(guest, "ONE")
    assert (r.status_code, r.json()["code"]) == (422, "guest")
    assert (await start(ann, "TWO")).status_code == 201


async def test_an_invitation_ends_with_the_role_of_who_sent_it(world: World, settle: Any) -> None:
    org, who, mate = await world.org("No lead now"), await world.person(), await world.person()
    ann = await world.join(org, project_role="lead")
    await on_project(org, ann, email=who.email)
    await on_project(org, ann, email=mate.email)
    path = f"{org.path}/projects/{org.project['id']}/members/{ann.id}"
    r = await org.owner.http.patch(path, json={"role": "viewer"}, headers={"If-Match": '"1"'})
    assert r.status_code == 200, r.text
    assert [i["expired"] for i in (await on_project(org))["invitations"]] == [True, True]
    # Another lead stands in for one of them
    await on_project(org, email=mate.email)
    for p in (who, mate):
        await p.http.post(f"/v1/me/join/{org.id}")
    await settle()
    assert [p["user_id"] for p in (await on_project(org))["people"]] == [str(mate.id)]


async def test_each_place_ends_by_itself(world: World, settle: Any) -> None:
    org, who = await world.org("Each"), await world.person()
    ann = await world.join(org)
    r = await ann.http.post(f"{org.path}/projects", json={"name": "Second", "code": "SEC"})
    second = r.json()
    await on_project(org, email=who.email)
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run(
            "UPDATE identity.guest_place SET expires_at = now() - interval '1 hour'"
            " WHERE org_id = :org",
            org=org.id,
        )
    # Renews the invitation, and the place on this project only
    await on_project(org, ann, email=who.email, project=second)
    [old] = (await on_project(org))["invitations"]
    assert old["expired"]
    assert (await who.http.post(f"/v1/me/join/{org.id}")).status_code == 200
    await settle()
    assert (await on_project(org))["people"] == []
    assert len((await on_project(org, ann, project=second))["people"]) == 1


async def test_someone_invited_to_work_here_is_no_client(world: World, settle: Any) -> None:
    org, who = await world.org("Hired"), await world.person()
    ann = await world.join(org, project_role="lead")
    await on_project(org, ann, email=who.email)
    [was] = (await on_project(org))["invitations"]
    r = await org.owner.http.post(f"{org.path}/invitations", json={"email": who.email})
    assert r.status_code == 201, r.text
    # No longer the lead's to see or take back
    assert (await on_project(org))["invitations"] == []
    path = f"{org.path}/projects/{org.project['id']}/clients/invitations/{was['id']}"
    assert (await ann.http.delete(path)).status_code == 404
    assert (await who.http.post(f"/v1/me/join/{org.id}")).status_code == 200
    await settle()
    me = (await who.http.get("/v1/me")).json()["organizations"]
    assert [o["role"] for o in me if o["name"] == "Hired"] == ["member"]
    assert (await on_project(org))["people"] == []


async def test_nobody_at_the_own_domain_is_a_client(
    world: World, dns: dict[str, bool | None]
) -> None:
    org = await world.org("Own domain")
    early = f"{uuid7()}@"
    domain = await verified(org, dns, "automatic")
    refused = await on_project(org, want=409, email=early + domain["name"])
    assert refused["code"] == "own_domain"
    # Invited before the domain was theirs
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run("UPDATE identity.domain SET verified_at = NULL WHERE org_id = :o", o=org.id)
    await on_project(org, email=early + domain["name"])
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run("UPDATE identity.domain SET verified_at = now() WHERE org_id = :o", o=org.id)
    http = world.browser()
    await http.post("/v1/auth/sign-up", json={"email": early + domain["name"]})
    token = (await newest(world, early + domain["name"], "sign_up")).token
    assert (await passkey_for(http, token)).status_code == 200
    [there] = (await http.get("/v1/me")).json()["organizations"]
    assert there["role"] == "member"


async def test_who_joins_while_the_project_is_in_the_trash(world: World, settle: Any) -> None:
    org, who = await world.org("Back again"), await world.person()
    await on_project(org, email=who.email)
    project = f"{org.path}/projects/{org.project['id']}"
    assert (await org.owner.http.delete(project)).status_code == 204
    assert (await who.http.post(f"/v1/me/join/{org.id}")).status_code == 200
    await settle()
    portal = f"{org.path}/portal/projects"
    assert (await who.http.get(portal)).json()["items"] == []
    r = await org.owner.http.post(f"{project}/restore")
    assert r.status_code in (200, 204), r.text
    await settle()
    assert [p["id"] for p in (await who.http.get(portal)).json()["items"]] == [org.project["id"]]


async def test_the_team_sees_by_which_address_a_client_came(world: World) -> None:
    org, guest = await world.org("Which"), await world.person("Kim")
    await world.add(org, guest, "guest")
    [seen] = (await on_project(org, email=guest.email))["people"]
    assert (seen["name"], seen["email"]) == ("Kim", guest.email)
