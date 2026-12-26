"""CLI-1, PRJ-1 and PRJ-6: clients, what a project is about, and how it is doing."""

import asyncio
from typing import Any

import pytest

from tests.world import Org, Person, World, audited

ACME: dict[str, Any] = {
    "name": "Acme", "currency": "EUR",
    "contacts": [{"name": "Jo Doe", "email": "jo@acme.test", "phone": "+44 20 7946 0000"}],
}  # fmt: skip


async def client(org: Org, who: Person, **more: Any) -> dict[str, Any]:
    r = await who.http.post(f"{org.path}/clients", json=ACME | more)
    assert r.status_code == 201, r.text
    return dict(r.json())


async def details(org: Org, who: Person) -> dict[str, Any]:
    r = await who.http.get(f"{org.path}/projects/{org.project['id']}")
    assert r.status_code == 200, r.text
    return dict(r.json())


async def edit(org: Org, who: Person, **values: Any) -> tuple[int, dict[str, Any]]:
    """With the newest version."""
    version = (await details(org, org.owner))["version"]
    r = await who.http.patch(
        f"{org.path}/projects/{org.project['id']}",
        json=values, headers={"If-Match": f'"{version}"'},
    )  # fmt: skip
    return r.status_code, r.json()


async def test_members_see_and_add_clients_but_guests_do_not(world: World) -> None:
    org = await world.org("Clients")
    guest = await world.join(org, "guest")
    made = await client(org, org.member)
    assert made["contacts"] == ACME["contacts"]
    one = f"{org.path}/clients/{made['id']}"
    assert (await org.member.http.get(one)).json()["contacts"] == ACME["contacts"]
    listed = (await org.member.http.get(f"{org.path}/clients", params={"q": "ACM"})).json()
    assert [c["name"] for c in listed["items"]] == ["Acme"]
    for path in (f"{org.path}/clients", one):
        assert (await guest.http.get(path)).status_code == 404
    assert (await guest.http.post(f"{org.path}/clients", json=ACME)).status_code == 404
    r = await org.member.http.post(f"{org.path}/clients", json=ACME | {"name": "ACME"})
    assert (r.status_code, r.json()["code"]) == (409, "name_taken")


async def test_a_client_is_changed_by_administrators_and_its_leads(world: World) -> None:
    org = await world.org("Changing clients")
    made = await client(org, org.member)
    path = f"{org.path}/clients/{made['id']}"

    async def rename(who: Person, name: str, version: int) -> int:
        r = await who.http.patch(path, json={"name": name}, headers={"If-Match": f'"{version}"'})
        return r.status_code

    lead = await world.join(org, project_role="lead")
    assert await rename(org.member, "Mine now", 1) == 403, "having added it is not enough"
    assert await rename(lead, "Not yet", 1) == 403, "the project is not for this client"
    assert (await edit(org, lead, client_id=made["id"]))[0] == 200
    assert await rename(lead, "Acme Ltd", 1) == 200
    assert await rename(org.owner, "Too late", 1) == 412
    assert (await org.owner.http.delete(path)).json()["code"] == "client_in_use"
    assert (await lead.http.delete(path)).status_code == 403
    assert (await edit(org, lead, client_id=None))[0] == 200
    assert (await org.owner.http.delete(path)).status_code == 204
    facts = [e["data"]["detail"] for a, e in await audited(world, org) if a == "client.changed"]
    assert facts == [{"fields": "name"}], "field names only"


async def test_a_client_shows_only_projects_you_may_open(world: World) -> None:
    org = await world.org("Discreet")
    made = await client(org, org.owner)
    await edit(org, org.owner, client_id=made["id"], name="Merger plans")
    path = f"{org.path}/clients/{made['id']}"
    assert [p["name"] for p in (await org.viewer.http.get(path)).json()["projects"]] == [
        "Merger plans"
    ]
    r = await org.member.http.get(path)
    assert r.json()["projects"] == []
    assert "Merger" not in r.text
    assert r.json()["may_change"] is False


@pytest.mark.parametrize("bad", [
    {"currency": "eur"}, {"name": " "}, {"contacts": [{"name": ""}]},
    {"contacts": [{"name": "J", "email": "nobody"}]},
    {"contacts": [{"name": "J", "phone": "javascript:alert(1)"}]},
])  # fmt: skip
async def test_a_client_is_checked(world: World, bad: dict[str, Any]) -> None:
    r = await world.a.owner.http.post(f"{world.a.path}/clients", json=ACME | bad)
    assert r.status_code == 422


async def test_only_leads_change_a_project(world: World) -> None:
    org = await world.org("Details")
    for role, code in (("manager", 403), ("contributor", 403), ("viewer", 403), ("", 404)):
        who = await world.join(org, project_role=role)
        assert (await edit(org, who, name="Taken"))[0] == code
    wanted = {
        "name": "New site", "start_on": "2026-01-01", "due_on": "2026-06-30", "status": "on_hold",
        "description": "Two lines\nof text",
    }  # fmt: skip
    code, after = await edit(org, org.owner, **wanted)
    assert code == 200
    assert {k: after[k] for k in wanted} == wanted
    assert after["lead_id"] == str(org.owner.id)
    for body, answer in (
        ({"due_on": "2025-01-01"}, "dates_out_of_order"),
        ({"client_id": world.b.client["id"]}, "unknown_client"),
        ({"lead_id": str(org.viewer.id)}, "not_a_lead"),
    ):
        code, said = await edit(org, org.owner, **body)
        assert (code, said["code"]) == (422, answer)
    assert (await edit(org, org.owner, lead_id=None))[0] == 422
    r = await org.owner.http.patch(
        f"{org.path}/projects/{org.project['id']}",
        json={"name": "Stale"}, headers={"If-Match": '"1"'},
    )  # fmt: skip
    assert (r.status_code, r.json()["current"]["name"]) == (412, "New site")


async def test_the_named_lead_always_holds_the_role(world: World) -> None:
    org = await world.org("Named")
    second = await world.join(org, project_role="lead")
    assert (await edit(org, org.owner, lead_id=str(second.id)))[0] == 200
    path = f"{org.path}/projects/{org.project['id']}/members"
    row = next(
        m for m in (await org.owner.http.get(path)).json()["members"]
        if m["principal_id"] == str(second.id)
    )  # fmt: skip
    r = await org.owner.http.patch(
        f"{path}/{second.id}", json={"role": "viewer"},
        headers={"If-Match": f'"{row["version"]}"'},
    )  # fmt: skip
    assert r.status_code == 200
    assert (await details(org, org.owner))["lead_id"] == str(org.owner.id)


async def test_closing_a_project_to_the_organization(world: World) -> None:
    org = await world.org("Closing")
    assert (await edit(org, org.owner, visibility="organization"))[0] == 200
    path = f"{org.path}/projects/{org.project['id']}"
    assert (await org.member.http.get(path)).status_code == 200
    assert (await edit(org, org.owner, visibility="private"))[0] == 200
    assert (await org.member.http.get(path)).status_code == 404
    kinds = [a for a, _ in await audited(world, org)]
    assert kinds.count("project.visibility_changed") == 2


async def test_status_updates_follow_each_other(world: World) -> None:
    org = await world.org("Health")
    path = f"{org.path}/projects/{org.project['id']}/updates"
    manager = await world.join(org, project_role="manager")
    body = {"health": "at_risk", "reason": "The client is late with texts"}
    assert (await manager.http.post(path, json=body)).status_code == 403
    assert (await org.owner.http.post(path, json=body)).status_code == 201
    r = await org.owner.http.post(path, json={"health": "on_track", "reason": "Texts are in"})
    assert r.status_code == 201
    assert (await org.owner.http.post(path, json=body | {"reason": " "})).status_code == 422
    r = await org.viewer.http.get(path, params={"limit": 1})
    assert [u["health"] for u in r.json()["items"]] == ["on_track"]
    r = await org.viewer.http.get(path, params={"cursor": r.json()["next_cursor"]})
    assert [u["reason"] for u in r.json()["items"]] == ["The client is late with texts"]
    assert (await details(org, org.viewer))["health"] == "on_track"
    assert (await org.member.http.get(path)).status_code == 404


async def test_projects_can_be_searched(world: World) -> None:
    org = await world.org("Search")
    await org.owner.http.post(f"{org.path}/projects", json={"name": "100% done", "code": "PCT"})
    await org.owner.http.post(
        f"{org.path}/projects", json={"name": "Open", "code": "OPN", "visibility": "organization"}
    )

    async def names(who: Person, **params: Any) -> list[str]:
        r = await who.http.get(f"{org.path}/projects", params=params)
        return [p["name"] for p in r.json()["items"]]

    found = await asyncio.gather(
        names(org.owner, q="0%"), names(org.owner, q="we"), names(org.owner, q="_"),
        names(org.owner, status="on_hold"), names(org.member), names(org.member, mine="true"),
    )  # fmt: skip
    assert found == [["100% done"], ["Website"], [], [], ["Open"], []]
