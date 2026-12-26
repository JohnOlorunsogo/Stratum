"""Creating organizations, inviting, joining by domain, roles, ownership and resets."""

import asyncio
import csv
from typing import Any
from uuid import uuid7

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity import joining, operator_view, organizations
from core.kit.db import Module
from tests.authenticator import Authenticator
from tests.test_sign_in import later, passkey_for
from tests.world import Org, Person, World, audited, letters, newest

V1 = {"If-Match": '"1"'}


async def me(who: Person) -> dict[str, Any]:
    return dict((await who.http.get("/v1/me")).json())


async def make(who: Person, name: str = "New firm") -> dict[str, Any]:
    r = await who.http.post("/v1/orgs", json={"name": name})
    assert r.status_code == 201, r.text
    return dict(r.json())


# --- creating ---------------------------------------------------------------


async def test_whoever_creates_an_organization_can_run_it(world: World) -> None:
    who = await world.person()
    org = await make(who)
    assert (org["role"], org["need"]) == ("owner", None)
    path = f"/v1/orgs/{org['id']}"
    assert (await who.http.get(f"{path}/audit-events")).status_code == 200
    r = await who.http.post(f"{path}/projects", json={"name": "First", "code": "ONE"})
    assert r.status_code == 201


async def test_suspicious_ones_wait_for_a_look(world: World, relay_engine: AsyncEngine) -> None:
    who = await world.person(domain="mailinator.com")
    org = await make(who)
    assert org["need"] == "held"
    r = await who.http.get(f"/v1/orgs/{org['id']}/projects")
    assert (r.status_code, r.json()["code"]) == (403, "held")
    waiting = {str(h.id): h for h in await operator_view.held(relay_engine)}
    assert waiting[org["id"]].held_reason == "disposable_email"
    await operator_view.decide(world.run.db, waiting[org["id"]].id, approve=True)
    assert (await who.http.get(f"/v1/orgs/{org['id']}/projects")).status_code == 200
    assert (await letters(world, who.email))[-1].kind == "organization_approved"


async def test_many_from_one_person_are_held(world: World) -> None:
    who = await world.person()
    made = [await make(who, f"Firm {i}") for i in range(4)]
    assert [o["need"] for o in made] == [None, None, None, "held"]


async def test_a_refused_one_disappears(world: World, relay_engine: AsyncEngine) -> None:
    who = await world.person(domain="yopmail.com")
    org = await make(who)
    held = next(h for h in await operator_view.held(relay_engine) if str(h.id) == org["id"])
    await operator_view.decide(world.run.db, held.id, approve=False)
    assert (await me(who))["organizations"] == []
    assert (await who.http.get(f"/v1/orgs/{org['id']}/projects")).status_code == 404
    gone = Org(held.id, who)
    assert (await audited(world, gone))[-1][0] == "organization.refused"


# --- invitations ------------------------------------------------------------


async def invite(org: Org, email: str, role: str = "member") -> httpx.Response:
    return await org.owner.http.post(f"{org.path}/invitations", json={"email": email, "role": role})


async def test_a_new_person_joins_from_the_email(world: World) -> None:
    org, email = await world.org("Inviting"), f"{uuid7()}@example.test"
    assert (await invite(org, email.upper(), "administrator")).status_code == 201
    letter = await newest(world, email, "invitation")
    assert "Inviting-owner invited you to join Inviting" in letter.text
    http = world.browser()
    r = await http.post("/v1/auth/invitation", json={"token": letter.token})
    assert (r.json()["next"], r.json()["organization"]) == ("new", "Inviting")
    assert (await passkey_for(http, r.json()["flow"])).status_code == 200
    mine = (await http.get("/v1/me")).json()
    assert [(o["name"], o["role"]) for o in mine["organizations"]] == [
        ("Inviting", "administrator")
    ]
    r = await world.browser().post("/v1/auth/invitation", json={"token": letter.token})
    assert r.status_code == 410, "it works once"
    actions = [a for a, _ in await audited(world, org)]
    assert actions[-3:] == ["invitation.sent", "member.added", "session.started"]


async def test_an_existing_person_joins_from_inside(world: World) -> None:
    org, who = await world.org("Second"), await world.person()
    await invite(org, who.email)
    token = (await newest(world, who.email, "invitation")).token

    async def state(http: httpx.AsyncClient) -> str:
        return str((await http.post("/v1/auth/invitation", json={"token": token})).json()["next"])

    assert await state(world.browser()) == "sign_in"
    assert await state((await world.person()).http) == "other_account"
    assert await state(who.http) == "join"
    offers = (await me(who))["offers"]
    assert [(o["name"], o["how"]) for o in offers] == [("Second", "invitation")]
    assert (await who.http.post(f"/v1/me/join/{org.id}")).json() == []
    assert (await who.http.get(f"{org.path}/projects")).status_code == 200


async def test_withdrawn_and_expired_invitations_do_nothing(world: World) -> None:
    org, who = await world.org("Withdrawn"), await world.person()
    made = (await invite(org, who.email)).json()
    token = (await newest(world, who.email, "invitation")).token
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run(
            "UPDATE identity.invitation SET expires_at = now() WHERE id = :id", id=made["id"]
        )
    assert (await who.http.post("/v1/auth/invitation", json={"token": token})).status_code == 410
    assert (await who.http.post(f"/v1/me/join/{org.id}")).status_code == 404
    listed = (await org.owner.http.get(f"{org.path}/invitations")).json()
    assert next(i for i in listed if i["id"] == made["id"])["expired"] is True
    r = await org.owner.http.post(f"{org.path}/invitations/{made['id']}/resend")
    assert r.json()["expired"] is False
    r = await org.owner.http.delete(f"{org.path}/invitations/{made['id']}")
    assert r.status_code == 204
    assert (await me(who))["offers"] == []
    assert (await who.http.post(f"/v1/me/join/{org.id}")).status_code == 404


async def test_who_may_invite(world: World) -> None:
    org = await world.org("Limits")
    admin = await world.join(org, "administrator")
    r = await org.member.http.post(f"{org.path}/invitations", json={"email": "x@example.test"})
    assert r.status_code == 403
    r = await admin.http.post(
        f"{org.path}/invitations", json={"email": "x@example.test", "role": "owner"}
    )
    assert r.json()["code"] == "owners_only"
    assert (await invite(org, org.member.email)).json()["code"] == "already_member"


async def test_an_invitation_ends_with_the_right_to_send_it(world: World) -> None:
    """Otherwise someone about to be removed could first invite another address of theirs."""
    org = await world.org("Fired")
    admin, owner = await world.join(org, "administrator"), await world.join(org, "owner")
    guests = [await world.person() for _ in range(3)]
    for by, who, role in (
        (admin, guests[0], "administrator"), (owner, guests[1], "owner"),
        (owner, guests[2], "member"),
    ):  # fmt: skip
        r = await by.http.post(f"{org.path}/invitations", json={"email": who.email, "role": role})
        assert r.status_code == 201, r.text
    assert (await change(org, org.owner, owner, role="administrator")).status_code == 200
    assert (await org.owner.http.delete(f"{org.path}/members/{admin.id}")).status_code == 204
    joined = [(await g.http.post(f"/v1/me/join/{org.id}")).status_code for g in guests]
    assert joined == [404, 404, 200], "an administrator may still invite members"
    actions = [a for a, _ in await audited(world, org)]
    assert actions.count("invitation.withdrawn") == 2


async def test_an_invitation_checks_its_sender_when_it_is_used(world: World) -> None:
    org, who = await world.org("Sender"), await world.person()
    admin = await world.join(org, "administrator")
    await admin.http.post(f"{org.path}/invitations", json={"email": who.email})
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run(
            "UPDATE identity.membership SET locked_at = now() WHERE org_id = :o AND user_id = :u",
            o=org.id, u=admin.id,
        )  # fmt: skip
    assert (await who.http.post(f"/v1/me/join/{org.id}")).status_code == 404


async def test_leaving_ends_an_open_invitation_to_the_same_person(world: World) -> None:
    org, who = await world.org("Way back"), await world.person()
    await invite(org, who.email, "administrator")
    await world.add(org, who)  # Let in another way, such as a request to join
    assert (await org.owner.http.delete(f"{org.path}/members/{who.id}")).status_code == 204
    assert (await who.http.post(f"/v1/me/join/{org.id}")).status_code == 404


async def test_only_an_owner_renews_an_owner_invitation(world: World) -> None:
    org = await world.org("Renewal")
    admin = await world.join(org, "administrator")
    made = (await invite(org, f"{uuid7()}@example.test", "owner")).json()
    path = f"{org.path}/invitations/{made['id']}/resend"
    assert (await admin.http.post(path)).json()["code"] == "owners_only"
    assert (await org.owner.http.post(path)).status_code == 200


async def test_one_address_is_not_flooded(world: World) -> None:
    org, email = await world.org("Flood"), f"{uuid7()}@example.test"
    made = await invite(org, email)
    path = f"{org.path}/invitations/{made.json()['id']}/resend"
    codes = [(await org.owner.http.post(path)).status_code for _ in range(5)]
    assert codes == [200] * 4 + [429]
    assert len(await letters(world, email)) == 5


async def test_changes_to_people_need_a_recent_sign_in(world: World) -> None:
    org = await world.org("Unattended")
    await later(world, org.owner.session_id)
    new = f"{uuid7()}@example.test"
    for method, path, body in (
        ("POST", "invitations", {"email": new, "role": "administrator"}),
        ("POST", "invitations/import", {"csv": new}),
        ("POST", f"invitations/{org.invitation}/resend", None),
        ("DELETE", f"members/{org.member.id}", None),
        ("POST", f"join-requests/{org.request}/decide", {"approve": True}),
        ("POST", "domains", {"name": "firm.test"}),
        ("POST", f"domains/{org.domain}/verify", None),
        ("DELETE", f"domains/{org.domain}", None),
    ):
        r = await org.owner.http.request(method, f"{org.path}/{path}", json=body)
        assert (r.status_code, r.json()["code"]) == (403, "confirm_sign_in"), path
    assert (await invite(org, new)).status_code == 201, "a plain member is no risk"


async def test_a_file_that_is_not_csv(world: World) -> None:
    org = await world.org("Broken file")
    text = "a@example.test," + "x" * 90_000
    with pytest.MonkeyPatch.context() as m:
        m.setattr("csv.reader", _broken)
        r = await org.owner.http.post(f"{org.path}/invitations/import", json={"csv": text})
    assert (r.status_code, r.json()["code"]) == (422, "csv_broken")


def _broken(*_: object, **__: object) -> Any:
    raise csv.Error


async def test_a_file_of_invitations(world: World) -> None:
    org = await world.org("Import")
    good = [f"{uuid7()}@example.test" for _ in range(3)]
    text = (
        "\ufeffName,Email,Role\r\n"
        f"Ann,{good[0]},\r\n"
        f"Bo,{good[1].upper()},Administrator\r\n"
        "\r\n"
        "Cy,not an email,member\r\n"
        f"Di,{good[2]},boss\r\n"
        f"Ed,{good[0]},member\r\n"
        f"Flo,{org.member.email},member\r\n"
    )
    r = await org.owner.http.post(f"{org.path}/invitations/import", json={"csv": text})
    assert [(x["row"], x["result"]) for x in r.json()["rows"]] == [
        (2, "invited"),
        (3, "invited"),
        (5, "not_an_email"),
        (6, "unknown_role"),
        (7, "repeated"),
        (8, "already_member"),
    ]
    listed = {i["email"]: i["role"] for i in
              (await org.owner.http.get(f"{org.path}/invitations")).json()}  # fmt: skip
    assert (listed[good[0]], listed[good[1]]) == ("member", "administrator")
    many = "\n".join(f"{i}@example.test" for i in range(201))
    r = await org.owner.http.post(f"{org.path}/invitations/import", json={"csv": many})
    assert (r.status_code, r.json()["code"]) == (422, "csv_rows")


# --- roles and ownership ----------------------------------------------------


async def change(org: Org, by: Person, who: Person, version: int = 1, **body: Any) -> Any:
    return await by.http.patch(
        f"{org.path}/members/{who.id}", json=body, headers={"If-Match": f'"{version}"'}
    )


async def test_roles_take_effect_and_have_limits(world: World) -> None:
    org = await world.org("Roles")
    admin = await world.join(org, "administrator")
    assert (await org.member.http.get(f"{org.path}/people")).status_code == 404
    assert (await change(org, org.owner, org.member, role="administrator")).status_code == 200
    assert (await org.member.http.get(f"{org.path}/people")).status_code == 200
    assert (await change(org, admin, org.member, 1, role="member")).status_code == 412
    assert (await change(org, admin, org.member, 2, role="member")).status_code == 200
    assert (await org.member.http.get(f"{org.path}/people")).status_code == 404
    for by, who, role in ((admin, org.member, "owner"), (admin, org.owner, "member")):
        r = await change(org, by, who, 3 if who is org.member else 1, role=role)
        assert (r.status_code, r.json()["code"]) == (403, "owners_only")
    r = await admin.http.delete(f"{org.path}/members/{org.owner.id}")
    assert r.json()["code"] == "owners_only"


async def test_only_owners_give_extra_permissions(world: World) -> None:
    org = await world.org("Extras")
    admin = await world.join(org, "administrator")
    for who in (admin, org.member, org.owner):
        r = await change(org, admin, who, extras=["billing"])
        assert (r.status_code, r.json()["code"]) == (403, "owners_only")
    assert (await change(org, org.owner, admin, extras=["auditor"])).status_code == 200
    assert (await admin.http.get(f"{org.path}/audit-events")).status_code == 200


async def test_a_lost_role_counts_before_the_permission_engine_knows(world: World) -> None:
    org = await world.org("Lagging")
    admin = await world.join(org, "administrator")
    assert (await change(org, org.owner, admin, extras=["auditor"])).status_code == 200
    # As when the engine is down at the moment of the change: it still has the old grants
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run(
            "UPDATE identity.membership SET role = 'member', extras = '{}'"
            " WHERE org_id = :o AND user_id = :u",
            o=org.id, u=admin.id,
        )  # fmt: skip
    r = await change(org, admin, admin, 2, role="administrator")
    assert (r.status_code, r.json()["code"]) == (403, "not_allowed")
    assert (await admin.http.get(f"{org.path}/people")).status_code == 404
    assert (await admin.http.get(f"{org.path}/audit-events")).status_code == 404


async def test_a_role_is_looked_up_again_once_it_is_our_turn(world: World) -> None:
    """Requests that were let through before a demotion must not act after it."""
    org = await world.org("Turns")
    admin = await world.join(org, "administrator")
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id, user_id=org.owner.id) as tx:
        await organizations.one_change_at_a_time(tx)
        waiting = asyncio.create_task(
            admin.http.post(f"{org.path}/invitations", json={"email": f"{uuid7()}@example.test"})
        )
        await asyncio.sleep(0.4)
        assert not waiting.done()
        await organizations.change_member(tx, world.run.authz, admin.id, 1, "member", None)
    assert (await waiting).json()["code"] == "not_allowed"


async def test_a_locked_owner_does_not_count_as_one(world: World) -> None:
    org = await world.org("Locked owner")
    other = await world.join(org, "owner")
    await lock(world, org, other)
    r = await org.owner.http.delete(f"{org.path}/members/{org.owner.id}")
    assert r.json()["code"] == "last_owner"
    await lock(world, org, org.member)
    r = await change(org, org.owner, org.member, role="owner")
    assert (r.status_code, r.json()["code"]) == (409, "locked")


async def lock(world: World, org: Org, who: Person) -> None:
    async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run(
            "UPDATE identity.membership SET locked_at = now() WHERE org_id = :o AND user_id = :u",
            o=org.id, u=who.id,
        )  # fmt: skip


async def test_the_last_owner_stays(world: World) -> None:
    org = await world.org("Lonely")
    r = await org.owner.http.delete(f"{org.path}/members/{org.owner.id}")
    assert (r.status_code, r.json()["code"]) == (409, "last_owner")
    assert (await change(org, org.owner, org.owner, role="member")).json()["code"] == "last_owner"


async def test_two_owners_leaving_at_once_leave_one(world: World) -> None:
    for _ in range(5):
        org = await world.org("Pair")
        second = await world.join(org, "owner")
        replies = await asyncio.gather(
            *(p.http.delete(f"{org.path}/members/{p.id}") for p in (org.owner, second))
        )
        assert sorted(r.status_code for r in replies) == [204, 409]


async def test_handing_over_ownership(world: World) -> None:
    org = await world.org("Handover")
    path, body = f"{org.path}/ownership", {"user_id": str(org.member.id)}
    await later(world, org.owner.session_id)
    assert (await org.owner.http.post(path, json=body)).json()["code"] == "confirm_sign_in"
    await later(world, org.owner.session_id, "-11 minutes")
    assert (await org.owner.http.post(path, json=body)).status_code == 204
    roles = {m["user_id"]: m["role"] for m in
             (await org.owner.http.get(f"{org.path}/people")).json()["items"]}  # fmt: skip
    assert roles == {
        str(org.member.id): "owner", str(org.owner.id): "administrator",
        str(org.viewer.id): "member",
    }  # fmt: skip
    assert (await org.owner.http.post(path, json=body)).json()["code"] == "owners_only"


async def test_anyone_may_leave(world: World) -> None:
    org = await world.org("Leaving")
    assert (await org.member.http.delete(f"{org.path}/members/{org.member.id}")).status_code == 204
    assert (await org.member.http.get(f"{org.path}/projects")).status_code == 404
    actions = await audited(world, org)
    left = [e["data"]["detail"] for action, e in actions if action == "member.removed"]
    assert left == [{"role": "member", "how": "left"}]


# --- resets -----------------------------------------------------------------


async def test_a_reset_opens_only_the_organization_that_approved_it(world: World) -> None:
    """Gate for lost access: one administrator cannot let someone into another organization."""
    first, second = await world.org("Approves"), await world.org("Never asked")
    who = first.member
    await world.add(second, who)
    r = await first.owner.http.post(f"{first.path}/members/{who.id}/reset")
    assert r.status_code == 202, r.text
    token = (await newest(world, who.email, "account_reset")).token
    http, device = world.browser(), Authenticator()
    r = await passkey_for(http, token, device=device)
    assert r.status_code == 200, r.text
    assert (await who.http.get("/v1/me")).status_code == 401
    assert [m["kind"] for m in (await http.get("/v1/me/methods")).json()["items"]] == ["passkey"]
    needs = {o["name"]: o["need"] for o in (await http.get("/v1/me")).json()["organizations"]}
    assert needs == {"Approves": None, "Never asked": "locked"}
    assert (await http.get(f"{first.path}/projects")).status_code == 200
    r = await http.get(f"{second.path}/projects")
    assert (r.status_code, r.json()["code"]) == (403, "locked")

    person = Person(who.id, who.email, http)
    for by, code in ((person, 403), (second.owner, 200)):
        r = await by.http.post(f"{second.path}/members/{who.id}/unlock")
        assert r.status_code == code
    assert (await http.get(f"{second.path}/projects")).status_code == 200


async def test_who_may_start_a_reset(world: World) -> None:
    org = await world.org("Resets")
    admin = await world.join(org, "administrator")
    for by, who, code in (
        (org.member, admin, "not_allowed"),
        (admin, org.owner, "owners_only"),
        (admin, admin, "own_reset"),
    ):
        r = await by.http.post(f"{org.path}/members/{who.id}/reset")
        assert r.json()["code"] == code


async def test_a_newer_reset_replaces_the_link(world: World) -> None:
    org = await world.org("Twice")
    path = f"{org.path}/members/{org.member.id}/reset"
    tokens = []
    for _ in range(2):
        await org.owner.http.post(path)
        tokens.append((await newest(world, org.member.email, "account_reset")).token)
    http = world.browser()
    codes = [(await http.post("/v1/auth/enrol", json={"token": t})).status_code for t in tokens]
    assert codes == [410, 200]


async def test_a_reset_dies_with_the_membership(world: World) -> None:
    org = await world.org("Gone")
    await org.owner.http.post(f"{org.path}/members/{org.member.id}/reset")
    token = (await newest(world, org.member.email, "account_reset")).token
    await org.owner.http.delete(f"{org.path}/members/{org.member.id}")
    assert (await passkey_for(world.browser(), token)).status_code == 410
    assert (await org.member.http.get("/v1/me")).status_code == 200


async def test_the_operator_helps_a_sole_owner(world: World) -> None:
    org = await world.org("Sole")
    await operator_view.reset(world.run.db, org.id, org.owner.email)
    token = (await newest(world, org.owner.email, "account_reset")).token
    http = world.browser()
    assert (await passkey_for(http, token)).status_code == 200
    assert (await http.get(f"{org.path}/people")).status_code == 200


async def test_the_operator_lets_a_sole_owner_back_in(world: World) -> None:
    org = await world.org("Shut out")
    await lock(world, org, org.owner)
    assert (await org.owner.http.get(f"{org.path}/people")).status_code == 403
    await operator_view.unlock(world.run.db, org.id, org.owner.email)
    assert (await org.owner.http.get(f"{org.path}/people")).status_code == 200
    action, event = (await audited(world, org))[-1]
    assert (action, event["actorid"]) == ("member.unlocked", None)


async def test_one_organization_does_not_cancel_anothers_reset(world: World) -> None:
    first, second = await world.org("First asks"), await world.org("Second asks")
    who = first.member
    await world.add(second, who)
    await first.owner.http.post(f"{first.path}/members/{who.id}/reset")
    token = (await newest(world, who.email, "account_reset")).token
    await second.owner.http.post(f"{second.path}/members/{who.id}/reset")
    r = await world.browser().post("/v1/auth/enrol", json={"token": token})
    assert r.status_code == 200


# --- domains ----------------------------------------------------------------


@pytest.fixture
def dns(monkeypatch: pytest.MonkeyPatch) -> dict[str, bool | None]:
    """What the DNS record looks like, for each domain. Missing means there is none."""
    answers: dict[str, bool | None] = {}

    async def look(name: str, _: object) -> bool | None:
        return answers.get(name, False)

    monkeypatch.setattr(joining, "has_record", look)
    return answers


async def verified(org: Org, dns: dict[str, bool | None], how: str) -> dict[str, Any]:
    name = f"{uuid7()}.test"
    made = (await org.owner.http.post(f"{org.path}/domains", json={"name": name})).json()
    path = f"{org.path}/domains/{made['id']}"
    r = await org.owner.http.post(f"{path}/verify")
    assert r.json()["code"] == "record_missing"
    r = await org.owner.http.patch(path, json={"joining": "automatic"}, headers=V1)
    assert r.json()["code"] == "not_verified"
    dns[name] = True
    r = await org.owner.http.post(f"{path}/verify")
    assert r.json()["verified"] is True
    r = await org.owner.http.patch(path, json={"joining": how}, headers={"If-Match": '"2"'})
    assert r.status_code == 200, r.text
    return dict(r.json())


async def test_joining_automatically(world: World, dns: dict[str, bool | None]) -> None:
    org = await world.org("Open")
    domain = (await verified(org, dns, "automatic"))["name"]
    http, email = world.browser(), f"kim@{domain}"
    await http.post("/v1/auth/sign-up", json={"email": email})
    token = (await newest(world, email, "sign_up")).token
    assert (await passkey_for(http, token)).status_code == 200
    orgs = (await http.get("/v1/me")).json()["organizations"]
    assert [(o["name"], o["role"]) for o in orgs] == [("Open", "member")]

    kim = (await http.get("/v1/me")).json()["user"]["id"]
    await org.owner.http.delete(f"{org.path}/members/{kim}")
    offers = (await http.post(f"/v1/me/join/{org.id}")).json()
    assert offers[0]["how"] == "requested", "someone who was removed has to ask"


async def test_joining_on_request(world: World, dns: dict[str, bool | None]) -> None:
    org = await world.org("Ask")
    domain = (await verified(org, dns, "request"))["name"]
    yes, no = await world.person("yes", domain), await world.person("no", domain)
    sub = await world.person("sub", f"eu.{domain}")
    assert (await me(sub))["offers"] == [], "a subdomain is another domain"
    for who in (yes, no):
        assert (await me(who))["offers"][0]["how"] == "request"
        assert (await who.http.post(f"/v1/me/join/{org.id}")).json()[0]["how"] == "requested"
        await who.http.post(f"/v1/me/join/{org.id}")
        assert (await who.http.get(f"{org.path}/projects")).status_code == 404
    asked = {r["email"]: r["id"] for r in
             (await org.owner.http.get(f"{org.path}/join-requests")).json()}  # fmt: skip
    for who, approve in ((yes, True), (no, False)):
        r = await org.owner.http.post(
            f"{org.path}/join-requests/{asked[who.email]}/decide", json={"approve": approve}
        )
        assert r.status_code == 204
    assert (await yes.http.get(f"{org.path}/projects")).status_code == 200
    assert (await letters(world, yes.email))[-1].kind == "join_approved"
    assert (await no.http.get(f"{org.path}/projects")).status_code == 404


async def test_a_domain_has_one_holder(world: World, dns: dict[str, bool | None]) -> None:
    a, b = await world.org("Holder"), await world.org("Rival")
    name = (await verified(a, dns, "off"))["name"]
    made = (await b.owner.http.post(f"{b.path}/domains", json={"name": name})).json()
    r = await b.owner.http.post(f"{b.path}/domains/{made['id']}/verify")
    assert (r.status_code, r.json()["code"]) == (409, "domain_taken")


@pytest.mark.parametrize(
    ("name", "code"),
    [("gmail.com", "public_domain"), ("GMail.com.", "public_domain"), ("localhost", "not_a_domain"),
     ("https://acme.test", "not_a_domain"), ("a..test", "not_a_domain")],
)  # fmt: skip
async def test_unusable_domains(world: World, name: str, code: str) -> None:
    r = await world.a.owner.http.post(f"{world.a.path}/domains", json={"name": name})
    assert (r.status_code, r.json()["code"]) == (422, code)


async def test_a_lost_record_warns_first_and_ends_a_week_later(
    world: World, dns: dict[str, bool | None], relay_engine: AsyncEngine
) -> None:
    org = await world.org("Lapsed")
    domain = await verified(org, dns, "automatic")

    async def recheck(by: str = "8 days") -> dict[str, Any]:
        async with world.run.db.transaction(Module.IDENTITY, org_id=org.id) as tx:
            await tx.run(
                "UPDATE identity.domain SET checked_at = checked_at - CAST(:by AS interval),"
                " failing_since = failing_since - CAST(:by AS interval) WHERE id = :id",
                by=by, id=domain["id"],
            )  # fmt: skip
        due = await operator_view.domains_due(relay_engine)
        await joining.recheck_domains(world.run.db, [d for d in due if str(d[1]) == domain["id"]])
        listed = (await org.owner.http.get(f"{org.path}/domains")).json()
        return dict(next(d for d in listed if d["id"] == domain["id"]))

    dns[domain["name"]] = None
    assert (await recheck())["failing_since"] is None, "no answer proves nothing"
    dns[domain["name"]] = False
    found = await recheck()
    assert found["failing_since"]
    assert found["verified"]
    assert (await letters(world, org.owner.email))[-1].kind == "domain_failing"
    dns[domain["name"]] = True
    assert (await recheck("2 days"))["failing_since"] is None
    dns[domain["name"]] = False
    await recheck()
    found = await recheck()
    assert (found["verified"], found["joining"]) == (False, "off")


# --- security rules ---------------------------------------------------------


async def rules(org: Org, version: int = 1, **values: Any) -> httpx.Response:
    return await org.owner.http.patch(org.path, json=values, headers={"If-Match": f'"{version}"'})


async def test_requiring_a_second_factor(world: World) -> None:
    org, elsewhere = await world.org("Strict"), await world.org("Relaxed")
    weak = await world.signed_in(org.member.id, org.member.email, ("google",))
    await world.add(elsewhere, weak)
    assert (await weak.http.get(f"{org.path}/projects")).status_code == 200
    assert (await rules(org, require_second_factor=True)).status_code == 200
    r = await weak.http.get(f"{org.path}/projects")
    assert (r.status_code, r.json()["code"]) == (403, "second_factor")
    assert (await weak.http.get(f"{elsewhere.path}/projects")).status_code == 200
    assert (await org.owner.http.get(f"{org.path}/projects")).status_code == 200
    from tests.world import app_code

    r = await weak.http.post("/v1/me/second-factor", json={"code": app_code()})
    assert r.status_code == 204, r.text
    assert (await weak.http.get(f"{org.path}/projects")).status_code == 200


async def test_an_administrator_cannot_lock_themself_out(world: World) -> None:
    org = await world.org("Careful")
    org.owner = await world.signed_in(org.owner.id, org.owner.email, ("google",))
    r = await rules(org, require_second_factor=True)
    assert (r.status_code, r.json()["code"]) == (409, "strengthen_first")


async def test_the_longest_session(world: World) -> None:
    org = await world.org("Short")
    assert (await rules(org, max_session_secs=60)).status_code == 422
    assert (await rules(org, max_session_secs=3600)).status_code == 200
    await later(world, org.member.session_id, "61 minutes")
    r = await org.member.http.get(f"{org.path}/projects")
    assert (r.status_code, r.json()["code"]) == (403, "sign_in_again")
    assert (await org.member.http.get("/v1/me")).json()["organizations"][0]["need"] == (
        "sign_in_again"
    )
    assert (await org.owner.http.get(f"{org.path}/projects")).status_code == 200


async def test_rule_changes_conflict_and_are_logged(world: World) -> None:
    org = await world.org("Logged")
    r = await rules(org, name="Renamed", require_second_factor=True)
    assert r.json()["version"] == 2
    assert (await rules(org, name="Late")).status_code == 412
    action, event = (await audited(world, org))[-1]
    assert action == "organization.changed"
    assert event["data"]["detail"] == {
        "changed": "name,require_second_factor",
        "require_second_factor": "true",
    }
    assert "Renamed" not in str(event)
