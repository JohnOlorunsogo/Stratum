"""An organization's own sign-in system: what it opens, and all that it must not."""

import secrets
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid7

import httpx
import pytest

from core.identity import joining, sessions
from core.identity.sso import Company
from core.kit import outside
from core.kit.config import Settings, settings
from core.kit.db import Module
from tests.test_providers import WEB, StandIn
from tests.test_providers import running as running
from tests.world import Org, Person, World, audited, letters

FIRST = {"If-Match": '"0"'}


class Firm:
    """An organization with a domain of its own and a sign-in system that answers for it."""

    def __init__(self, world: World, org: Org, it: StandIn, domain: str) -> None:
        self.world, self.org, self.it, self.domain = world, org, it, domain
        self.path = f"/v1/orgs/{org.id}/single-sign-on"

    @property
    def owner(self) -> Person:
        return self.org.owner

    async def connect(self, **other: str) -> httpx.Response:
        body = {"issuer": self.it.base, "client_id": "firm", "client_secret": "stand-in-secret"}
        now = (await self.owner.http.get(self.path)).headers["etag"]
        return await self.owner.http.put(self.path, json=body | other, headers={"If-Match": now})

    async def change(self, **values: bool) -> httpx.Response:
        now = (await self.owner.http.get(self.path)).headers["etag"]
        return await self.owner.http.patch(self.path, json=values, headers={"If-Match": now})

    async def ready(self, **values: bool) -> None:
        assert (await self.connect()).status_code == 200
        r = await self.owner.http.post(f"{self.path}/test")
        assert await self.back(self.owner.http, r, self.someone()) == (f"/o/{self.org.id}/settings")
        if values:
            assert (await self.change(**values)).status_code == 200

    def someone(self, name: str = "Robin", **claims: Any) -> dict[str, Any]:
        email = f"{name.lower()}-{uuid7()}@{self.domain}"
        return {"sub": secrets.token_hex(8), "email": email, "name": f"{name} Vale"} | claims

    async def back(self, http: httpx.AsyncClient, r: httpx.Response, person: dict[str, Any]) -> str:
        assert r.status_code == 200, r.text
        asked = {k: v[0] for k, v in parse_qs(urlsplit(r.json()["url"]).query).items()}
        code = secrets.token_hex(8)
        self.it.waiting[code] = (asked, person)
        assert asked["redirect_uri"] == f"{WEB}/v1/auth/callback/sso/{self.org.id}"
        return await self.returns(http, asked["state"], code)

    async def returns(
        self, http: httpx.AsyncClient, state: str, code: str, at: UUID | None = None, **more: str
    ) -> str:
        r = await http.get(
            f"/v1/auth/callback/sso/{at or self.org.id}",
            params={"state": state, "code": code} | more,
        )
        assert r.status_code == 303, r.text
        return str(r.headers["location"].removeprefix(WEB))

    async def arrive(self, http: httpx.AsyncClient, person: dict[str, Any]) -> str:
        """From the sign-in page."""
        body = {"email": f"x@{self.domain}", "back": "/here"}
        return await self.back(http, await http.post("/v1/auth/sso", json=body), person)

    async def go_on(self, who: Person, person: dict[str, Any]) -> str:
        """From inside, already signed in."""
        r = await who.http.post(f"/v1/auth/sso/{self.org.id}", json={"back": "/here"})
        return await self.back(who.http, r, person)

    async def need(self, http: httpx.AsyncClient) -> str | None:
        r = await http.get(f"/v1/orgs/{self.org.id}/members")
        return None if r.status_code == 200 else str(r.json()["code"])


@pytest.fixture
async def firm(
    world: World,
    running: StandIn,
    monkeypatch: pytest.MonkeyPatch,
) -> Firm:
    async def yes(name: str, domain_id: UUID) -> bool:
        return True

    monkeypatch.setattr(joining, "has_record", yes)
    running.issuer = running.base
    monkeypatch.setattr(running, "ways", ["client_secret_post"])
    org = await world.org(f"firm-{uuid7()}")
    name = f"{uuid7()}.example"
    r = await org.owner.http.post(f"/v1/orgs/{org.id}/domains", json={"name": name})
    r = await org.owner.http.post(f"/v1/orgs/{org.id}/domains/{r.json()['id']}/verify")
    assert r.json()["verified"]
    return Firm(world, org, running, name)


# --- setting it up ----------------------------------------------------------


async def test_it_is_used_only_after_the_owner_tried_it(firm: Firm) -> None:
    r = await firm.connect()
    assert r.json()["connection"]["tested_at"] is None
    assert "stand-in-secret" not in r.text
    r = await firm.world.browser().post("/v1/auth/sso", json={"email": f"x@{firm.domain}"})
    assert (r.status_code, r.json()["code"]) == (404, "no_single_sign_on")
    r = await firm.change(required=True)
    assert (r.status_code, r.json()["code"]) == (409, "sso_untested")
    await firm.ready(required=True)
    found = (await firm.owner.http.get(firm.path)).json()["connection"]
    assert found["tested_at"]
    assert found["required"]
    kinds = [a for a, _ in await audited(firm.world, firm.org)]
    assert {"sso.saved", "sso.tested", "sso.changed"} <= set(kinds)
    assert (await letters(firm.world, firm.owner.email))[-1].kind == "sso_changed"


async def test_only_owners_decide_who_can_be_anyone(firm: Firm) -> None:
    await firm.ready()
    admin = await firm.world.join(firm.org, "administrator")
    member = await firm.world.join(firm.org)
    body = {"issuer": firm.it.base, "client_id": "mine", "client_secret": "x"}
    v = {"If-Match": '"1"'}
    assert (await admin.http.get(firm.path)).status_code == 200
    assert (await member.http.get(firm.path)).status_code == 404
    for who in (admin, member):
        for r in (
            await who.http.put(firm.path, json=body, headers=v),
            await who.http.patch(firm.path, json={"required": True}, headers=v),
            await who.http.delete(firm.path),
            await who.http.post(f"{firm.path}/test"),
        ):
            assert r.status_code == 403


async def test_another_system_starts_over(firm: Firm) -> None:
    await firm.ready(required=True)
    http = firm.world.browser()
    robin = firm.someone()
    assert await firm.arrive(http, robin) == "/here"
    # A new secret changes nothing else
    now = (await firm.connect()).json()["connection"]
    assert now["required"]
    assert now["tested_at"]
    assert await firm.need(http) is None
    now = (await firm.connect(client_id="other")).json()["connection"]
    assert not now["required"]
    assert now["tested_at"] is None
    assert await firm.need(http) == "sign_in_again"
    # The same id over there is someone else now
    await firm.ready()
    other = firm.someone("Kim", sub=robin["sub"])
    kim = firm.world.browser()
    assert await firm.arrive(kim, other) == "/here"
    assert (await kim.get("/v1/me")).json()["user"]["email"] == other["email"]


async def test_wrong_settings_are_refused(firm: Firm) -> None:
    r = await firm.connect(issuer=f"{firm.it.base}/nothing")
    assert (r.status_code, r.json()["code"]) == (422, "sso_not_found")
    # One that speaks for everyone, as Microsoft's shared address does
    firm.it.issuer = firm.it.base + "/{tenantid}/v2.0"
    assert (await firm.connect()).json()["code"] == "sso_not_found"
    firm.it.issuer = firm.it.base
    assert (await firm.connect()).status_code == 200
    r = await firm.owner.http.put(
        firm.path, headers={"If-Match": '"1"'},
        json={"issuer": firm.it.base, "client_id": "other"},
    )  # fmt: skip
    assert r.json()["code"] == "sso_needs_secret"
    r = await firm.owner.http.put(
        firm.path, headers=FIRST,
        json={"issuer": firm.it.base, "client_id": "firm", "client_secret": "x"},
    )  # fmt: skip
    assert r.status_code == 412


async def test_it_needs_a_domain(firm: Firm) -> None:
    other = await firm.world.org(f"firm-{uuid7()}")
    r = await other.owner.http.put(
        f"/v1/orgs/{other.id}/single-sign-on", headers=FIRST,
        json={"issuer": firm.it.base, "client_id": "firm", "client_secret": "x"},
    )  # fmt: skip
    assert (r.status_code, r.json()["code"]) == (409, "sso_needs_domain")
    await firm.ready()
    domains = f"/v1/orgs/{firm.org.id}/domains"
    held = next(d for d in (await firm.owner.http.get(domains)).json() if d["name"] == firm.domain)
    r = await firm.owner.http.delete(f"{domains}/{held['id']}")
    assert (r.status_code, r.json()["code"]) == (409, "sso_needs_domain")
    assert (await firm.owner.http.delete(firm.path)).status_code == 204
    assert (await firm.owner.http.delete(f"{domains}/{held['id']}")).status_code == 204


# --- coming through it ------------------------------------------------------


@pytest.mark.parametrize("ways", [["client_secret_post"], ["client_secret_basic"]])
async def test_someone_new_becomes_a_member(
    firm: Firm, ways: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(firm.it, "ways", ways)
    await firm.ready(required=True)
    http, robin = firm.world.browser(), firm.someone()
    assert await firm.arrive(http, robin) == "/here"
    me = (await http.get("/v1/me")).json()
    assert (me["user"]["email"], me["user"]["name"]) == (robin["email"], "Robin Vale")
    assert [(o["role"], o["need"]) for o in me["organizations"]] == [("member", None)]
    # Again, in another browser and with another address: still the same person
    again = firm.world.browser()
    await firm.arrive(again, robin | {"email": f"new@{firm.domain}"})
    assert (await again.get("/v1/me")).json()["user"]["id"] == me["user"]["id"]


async def test_new_people_only_where_that_is_wanted(firm: Firm) -> None:
    await firm.ready(adds_people=False)
    http, robin = firm.world.browser(), firm.someone()
    assert await firm.arrive(http, robin) == "/sign-in?problem=sso_not_member"
    assert (await http.get("/v1/me")).status_code == 401
    r = await firm.owner.http.post(
        f"/v1/orgs/{firm.org.id}/invitations",
        json={"email": robin["email"], "role": "administrator"},
    )
    assert r.status_code == 201, r.text
    assert await firm.arrive(http, robin) == "/here"
    assert (await http.get("/v1/me")).json()["organizations"][0]["role"] == "administrator"
    # Removed is removed, whatever the other system says
    await firm.change(adds_people=True)
    who = (await http.get("/v1/me")).json()["user"]["id"]
    r = await firm.owner.http.delete(f"/v1/orgs/{firm.org.id}/members/{who}")
    assert r.status_code == 204
    back = await firm.arrive(firm.world.browser(), robin)
    assert back == "/sign-in?problem=sso_not_member"


async def test_it_opens_its_own_organization_only(firm: Firm) -> None:
    """Whoever runs the other system can claim to be anyone at its domain."""
    await firm.ready()
    victim = await firm.world.person("Vic", domain=firm.domain)
    await firm.world.add(firm.org, victim)
    private = await firm.world.org(f"firm-{uuid7()}")
    await firm.world.add(private, victim)

    http = firm.world.browser()
    assert await firm.arrive(http, firm.someone(email=victim.email)) == "/here"
    assert (await http.get("/v1/me")).json()["user"]["id"] == str(victim.id)
    assert await firm.need(http) is None
    r = await http.get(f"/v1/orgs/{private.id}/projects")
    assert (r.status_code, r.json()["code"]) == (403, "sign_in_again")
    # Nor the account, which would open the rest
    for r in (
        await http.post("/v1/me/passkeys/options"),
        await http.put("/v1/me/password", json={"password": "a new long password"}),
        await http.post("/v1/me/app"),
        await http.post("/v1/me/recovery-codes"),
        await http.patch("/v1/me", json={"name": "Mallory"}),
        await http.post("/v1/orgs", json={"name": "Mallory and Co"}),
        await http.post("/v1/auth/provider/google", json={"purpose": "link"}),
    ):
        assert r.status_code in (403, 404), r.text
    assert (await http.get("/v1/me")).json()["user"]["name"] == "Vic"
    # Their own session is as it was
    assert (await victim.http.get(f"/v1/orgs/{private.id}/projects")).status_code == 200


async def test_owners_never_come_through_it(firm: Firm) -> None:
    await firm.ready(required=True)
    claimed = firm.someone()
    async with firm.world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        await tx.run(
            "UPDATE identity.user_account SET email = :e WHERE id = :id",
            e=claimed["email"], id=firm.owner.id,
        )  # fmt: skip
    http = firm.world.browser()
    assert await firm.arrive(http, claimed) == "/sign-in?problem=sso_owner"
    assert (await http.get("/v1/me")).status_code == 401
    # And they are not locked out by it
    assert await firm.need(firm.owner.http) is None


async def test_only_addresses_at_its_domains(firm: Firm) -> None:
    await firm.ready()
    outsider = await firm.world.person()
    for claims in (
        {"email": outsider.email},
        {"email": f"robin@{firm.domain}", "email_verified": False},
        {"email": ""},
    ):
        http = firm.world.browser()
        assert await firm.arrive(http, firm.someone(**claims)) == "/sign-in?problem=sso_address"
        assert (await http.get("/v1/me")).status_code == 401


async def test_members_must_come_through_it_once_required(firm: Firm) -> None:
    member = await firm.world.join(firm.org)
    guest = await firm.world.join(firm.org, "guest")
    await firm.ready()
    assert await firm.need(member.http) is None
    await firm.change(required=True)
    assert await firm.need(member.http) == "single_sign_on"
    mine = (await member.http.get("/v1/me")).json()["organizations"][0]
    assert (mine["need"], mine["single_sign_on"]) == ("single_sign_on", True)
    assert (await guest.http.get("/v1/me")).json()["organizations"][0]["need"] is None
    # Their address is elsewhere, but they are signed in at both ends
    robin = firm.someone(email="robin@elsewhere.example")
    assert await firm.go_on(member, robin) == "/here"
    assert await firm.need(member.http) is None
    # From then on it is them, also from the sign-in page
    http = firm.world.browser()
    assert await firm.arrive(http, robin) == "/here"
    assert (await http.get("/v1/me")).json()["user"]["id"] == str(member.id)
    # Nobody else can say the same
    other = await firm.world.join(firm.org)
    assert await firm.go_on(other, robin) == "/here?problem=other_person"
    assert await firm.need(other.http) == "single_sign_on"


async def test_a_session_from_one_firm_does_not_vouch_in_another(firm: Firm) -> None:
    """Someone who runs one system and works elsewhere could otherwise pass as their colleague."""
    await firm.ready()
    victim = firm.someone("Vic")
    http = firm.world.browser()
    await firm.arrive(http, victim)
    who = (await http.get("/v1/me")).json()["user"]["id"]

    second = Firm(
        firm.world, await firm.world.org(f"firm-{uuid7()}"), firm.it, f"{uuid7()}.example"
    )
    base = f"/v1/orgs/{second.org.id}/domains"
    made = (await second.owner.http.post(base, json={"name": second.domain})).json()
    await second.owner.http.post(f"{base}/{made['id']}/verify")
    await second.ready(required=True)
    await firm.world.add(second.org, Person(UUID(who), victim["email"], http))
    session = Person(UUID(who), victim["email"], http)
    # An account over there that belongs to nobody at its domain
    assert await second.go_on(session, second.someone(email="m@elsewhere.example")) == (
        "/here?problem=sso_address"
    )
    assert await second.need(http) == "single_sign_on"


async def another(firm: Firm) -> Firm:
    made = Firm(firm.world, await firm.world.org(f"firm-{uuid7()}"), firm.it, f"{uuid7()}.example")
    base = f"/v1/orgs/{made.org.id}/domains"
    domain = (await made.owner.http.post(base, json={"name": made.domain})).json()
    await made.owner.http.post(f"{base}/{domain['id']}/verify")
    return made


async def test_a_code_goes_only_to_the_system_that_was_asked(firm: Firm) -> None:
    """One firm's system could send someone on to another's, with a question of its own making."""
    await firm.ready()
    second = await another(firm)
    await second.ready()
    http = firm.world.browser()
    r = await http.post("/v1/auth/sso", json={"email": f"x@{firm.domain}", "back": "/here"})
    asked = {k: v[0] for k, v in parse_qs(urlsplit(r.json()["url"]).query).items()}
    code = secrets.token_hex(8)
    firm.it.waiting[code] = (asked, firm.someone())
    came = await firm.returns(http, asked["state"], code, at=second.org.id)
    assert came == "/sign-in?problem=expired"
    # The code was given to nobody
    assert code in firm.it.waiting
    # A provider that says who it is has to be the one that was asked
    came = await firm.returns(http, asked["state"], code, iss="https://elsewhere.example")
    assert came == "/sign-in?problem=provider_failed"
    assert code in firm.it.waiting


async def test_a_session_from_one_firm_links_to_nobody_new_in_another(firm: Firm) -> None:
    await firm.ready()
    victim, http = firm.someone("Vic"), firm.world.browser()
    await firm.arrive(http, victim)
    who = (await http.get("/v1/me")).json()["user"]["id"]
    second = await another(firm)
    await second.ready(required=True)
    session = Person(UUID(who), victim["email"], http)
    await firm.world.add(second.org, session)
    # This time at a domain of the second firm, and unknown there
    assert await second.go_on(session, second.someone()) == "/here?problem=other_person"
    assert await second.need(http) == "single_sign_on"


async def test_a_second_account_with_the_same_address(firm: Firm) -> None:
    """In many systems people can change their own address."""
    await firm.ready()
    member = await firm.world.person("Mel", domain=firm.domain)
    await firm.world.add(firm.org, member)
    first = firm.someone(email=member.email)
    assert await firm.arrive(firm.world.browser(), first) == "/here"
    other = firm.someone(email=member.email)
    http = firm.world.browser()
    assert await firm.arrive(http, other) == "/sign-in?problem=sso_other_account"
    assert (await http.get("/v1/me")).status_code == 401
    # Someone who signed in their own way decides which account is theirs
    assert await firm.go_on(member, other) == "/here"
    assert await firm.arrive(firm.world.browser(), other) == "/here"
    assert await firm.arrive(firm.world.browser(), first) == "/sign-in?problem=sso_other_account"


async def test_a_system_that_changed_meanwhile_vouches_for_nobody(
    firm: Firm, monkeypatch: pytest.MonkeyPatch
) -> None:
    await firm.ready()
    real, http = Company.profile, firm.world.browser()

    async def slow(self: Company, *args: Any) -> Any:
        found = await real(self, *args)
        assert (await firm.owner.http.delete(firm.path)).status_code == 204
        return found

    monkeypatch.setattr(Company, "profile", slow)
    assert await firm.arrive(http, firm.someone()) == "/sign-in?problem=expired"
    assert (await http.get("/v1/me")).status_code == 401


async def test_whoever_runs_the_system_sees_nothing_else_of_a_person(firm: Firm) -> None:
    await firm.ready()
    victim = await firm.world.person("Vic", domain=firm.domain)
    await firm.world.add(firm.org, victim)
    private = await firm.world.org(f"private-{uuid7()}")
    await firm.world.add(private, victim)
    http = firm.world.browser()
    await firm.arrive(http, firm.someone(email=victim.email))
    me = (await http.get("/v1/me")).json()
    assert ([o["id"] for o in me["organizations"]], me["own"]) == ([str(firm.org.id)], False)
    for r in (
        await http.get("/v1/me/sessions"),
        await http.get("/v1/me/methods"),
        await http.delete(f"/v1/me/sessions/{victim.session_id}"),
    ):
        assert (r.status_code, r.json()["code"]) == (403, "confirm_sign_in"), r.text
    theirs = (await victim.http.get("/v1/me")).json()
    assert (len(theirs["organizations"]), theirs["own"]) == (2, True)
    assert (await http.post("/v1/auth/sign-out")).status_code == 204


async def test_keys_do_not_outlive_it(firm: Firm) -> None:
    await firm.ready(required=True)
    http, robin = firm.world.browser(), firm.someone()
    await firm.arrive(http, robin)
    keys = f"/v1/orgs/{firm.org.id}/api-keys"

    async def key(of: httpx.AsyncClient) -> httpx.AsyncClient:
        r = await of.post(keys, json={"name": "Robot", "days": 90})
        assert r.status_code == 201, r.text
        program = firm.world.browser()
        program.headers["authorization"] = f"Bearer {r.json()['secret']}"
        return program

    theirs, owners = await key(http), await key(firm.owner.http)
    projects = f"/v1/orgs/{firm.org.id}/projects"
    assert (await theirs.get(projects)).status_code == 200
    # They were shut out over there, so they come no more
    async with firm.world.run.db.transaction(Module.IDENTITY, org_id=firm.org.id) as tx:
        await tx.run(
            "UPDATE identity.sso_person SET seen_at = now() - interval '31 days'"
            " WHERE org_id = :org",
            org=firm.org.id,
        )
    r = await theirs.get(projects)
    assert (r.status_code, r.json()["code"]) == (403, "single_sign_on")
    assert (await owners.get(projects)).status_code == 200
    await firm.arrive(firm.world.browser(), robin)
    assert (await theirs.get(projects)).status_code == 200
    # Without the system there is nobody who said who they are
    assert (await firm.owner.http.delete(firm.path)).status_code == 204
    assert (await theirs.get(projects)).status_code == 401
    assert (await owners.get(projects)).status_code == 200


async def test_a_smaller_plan_lets_go_of_it(firm: Firm, monkeypatch: pytest.MonkeyPatch) -> None:
    await firm.ready(required=True)
    async with firm.world.run.db.transaction(Module.IDENTITY, org_id=firm.org.id) as tx:
        await tx.run(
            "UPDATE identity.organization SET plan = 'team', ends_at = NULL WHERE id = :org",
            org=firm.org.id,
        )
    monkeypatch.setattr(Settings, "sells", True)
    # It goes on working, and nobody is shut out by it
    assert await firm.arrive(firm.world.browser(), firm.someone()) == "/here"
    assert (await firm.change(required=False)).status_code == 200
    r = await firm.change(required=True)
    assert (r.status_code, r.json()["code"]) == (402, "not_in_plan")


async def test_it_lasts_for_a_while(firm: Firm) -> None:
    await firm.ready(required=True)
    http = firm.world.browser()
    await firm.arrive(http, firm.someone())
    session = Person(uuid7(), "", http).session_id

    async def came(ago: str) -> None:
        async with firm.world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
            await tx.run(
                "UPDATE identity.session SET through = jsonb_build_object(CAST(:org AS text),"
                " to_char(now() - CAST(:ago AS interval), 'YYYY-MM-DD\"T\"HH24:MI:SSOF'))"
                " WHERE id = :id",
                org=str(firm.org.id), ago=ago, id=session,
            )  # fmt: skip

    async with firm.world.run.db.transaction(Module.IDENTITY, org_id=firm.org.id) as tx:
        await tx.run(
            "UPDATE identity.organization SET sso_since = now() - interval '30 days'"
            " WHERE id = :id", id=firm.org.id,
        )  # fmt: skip
    await came("6 days")
    assert await firm.need(http) is None
    await came("8 days")
    assert await firm.need(http) == "single_sign_on"
    await came("2 hours")
    async with firm.world.run.db.transaction(Module.IDENTITY, org_id=firm.org.id) as tx:
        await tx.run(
            "UPDATE identity.organization SET max_session_secs = 3600 WHERE id = :id",
            id=firm.org.id,
        )
    assert await firm.need(http) == "single_sign_on"


async def test_sensitive_changes_ask_the_same_system_again(firm: Firm) -> None:
    await firm.ready()
    http = firm.world.browser()
    robin = firm.someone()
    r = await firm.owner.http.post(
        f"/v1/orgs/{firm.org.id}/invitations",
        json={"email": robin["email"], "role": "administrator"},
    )
    await firm.arrive(http, robin)
    keys, body = f"/v1/orgs/{firm.org.id}/api-keys", {"name": "Mine", "days": 30}
    assert (await http.post(keys, json=body)).status_code == 201
    session = Person(uuid7(), "", http).session_id
    async with firm.world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        old = (sessions.datetime.now(sessions.UTC) - sessions.timedelta(minutes=11)).isoformat()
        await tx.run(
            "UPDATE identity.session SET through = jsonb_build_object(CAST(:o AS text),"
            " CAST(:at AS text)) WHERE id = :id", o=str(firm.org.id), at=old, id=session,
        )  # fmt: skip
    async with firm.world.run.db.transaction(Module.IDENTITY, org_id=firm.org.id) as tx:
        await tx.run(
            "UPDATE identity.organization SET sso_since = sso_since - interval '1 day'"
            " WHERE id = :id", id=firm.org.id,
        )  # fmt: skip
    r = await http.post(keys, json=body)
    assert (r.status_code, r.json()["code"]) == (403, "confirm_sign_in")
    r = await http.post(f"/v1/auth/sso/{firm.org.id}", json={"back": "/here", "again": True})
    assert "prompt=login" in r.json()["url"]
    await firm.back(http, r, robin)
    assert (await http.post(keys, json=body)).status_code == 201


async def test_a_way_of_their_own_by_email(firm: Firm) -> None:
    await firm.ready()
    http, robin = firm.world.browser(), firm.someone()
    await firm.arrive(http, robin)
    assert (await firm.owner.http.delete(firm.path)).status_code == 204
    assert await firm.need(http) == "sign_in_again"
    r = await firm.world.browser().post("/v1/auth/recover", json={"email": robin["email"]})
    assert r.status_code == 202
    letter = (await letters(firm.world, robin["email"]))[-1]
    assert letter.kind == "first_way_in"
    r = await firm.world.browser().post("/v1/auth/enrol", json={"token": letter.token})
    assert r.json()["purpose"] == "recover"


async def test_answers_that_are_not_for_us(firm: Firm) -> None:
    await firm.ready()
    for claims in ({"aud": "someone-else"}, {"nonce": "old"}, {"iss": "https://evil.example"},
                   {"azp": "someone-else"}, {"sub": ""}):  # fmt: skip
        http = firm.world.browser()
        back = await firm.arrive(http, firm.someone(**claims))
        assert back == "/sign-in?problem=provider_failed", claims
    # In another browser than the one that set out
    http = firm.world.browser()
    r = await http.post("/v1/auth/sso", json={"email": f"x@{firm.domain}"})
    back = await firm.back(firm.world.browser(), r, firm.someone())
    assert back == "/sign-in?problem=expired"
    # Someone else sat down meanwhile
    member, other = await firm.world.join(firm.org), await firm.world.join(firm.org)
    r = await member.http.post(f"/v1/auth/sso/{firm.org.id}", json={"back": "/here"})
    member.http.cookies.set("access", other.http.cookies["access"], domain="core.test")
    assert await firm.back(member.http, r, firm.someone()) == "/here?problem=other_person"


async def test_who_is_not_there_learns_nothing(firm: Firm) -> None:
    await firm.ready()
    stranger = await firm.world.person()
    r = await stranger.http.post(f"/v1/auth/sso/{firm.org.id}", json={})
    assert r.status_code == 404
    assert (await stranger.http.get(firm.path)).status_code == 404


# --- calls to addresses that customers type ---------------------------------


@pytest.mark.parametrize(
    "url",
    ["http://example.com", "https://user:pw@example.com", "https://example.com:8443", "ftp://x",
     "https://", "file:///etc/passwd", "http://localhost:58080", "https://127.0.0.1"],
)  # fmt: skip
async def test_only_plain_https(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings(), "env", "production")
    with pytest.raises(ValueError, match=r"address|port"):
        await outside.fetch(url)


@pytest.mark.parametrize(
    ("address", "public"),
    [("93.184.215.14", True), ("2606:4700::1", True), ("127.0.0.1", False), ("10.0.0.5", False),
     ("169.254.169.254", False), ("192.168.1.1", False), ("172.17.0.1", False), ("0.0.0.0", False),
     ("100.64.0.1", False), ("::1", False), ("fd00::1", False), ("fe80::1", False),
     ("::ffff:10.0.0.5", False), ("64:ff9b::a00:5", False), ("2002:a00:5::", False),
     ("224.0.0.1", False)],
)  # fmt: skip
async def test_only_public_addresses(
    address: str, public: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings(), "env", "production")

    async def lookup(*_: Any, **__: Any) -> list[Any]:
        return [(0, 0, 0, "", ("93.184.215.14", 443)), (0, 0, 0, "", (address, 443))]

    monkeypatch.setattr(outside.asyncio.get_running_loop(), "getaddrinfo", lookup)
    if public:
        assert await outside._find("sso.example.com") == "93.184.215.14"
    else:
        with pytest.raises(ValueError, match="not a public address"):
            await outside._find("sso.example.com")
