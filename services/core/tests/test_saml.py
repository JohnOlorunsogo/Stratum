"""SAML through the Polis of the local stack: that its answers count, and only the right ones."""

import base64
import re
from collections.abc import Callable
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid7

import httpx
import pytest

from core.identity import joining
from core.kit import outside
from core.kit.config import Settings, settings
from tests.saml import TRANSIENT, SamlSystem
from tests.test_providers import WEB, StandIn
from tests.test_providers import running as running
from tests.test_sso import Firm
from tests.world import World, audited, letters

Change = Callable[[str], str]


class SamlFirm(Firm):
    """An organization whose sign-in system speaks SAML."""

    system: SamlSystem

    async def connect(self, **other: str) -> httpx.Response:
        now = (await self.owner.http.get(self.path)).headers["etag"]
        body = other or {"metadata": self.system.metadata()}
        return await self.owner.http.put(
            f"{self.path}/saml", json=body, headers={"If-Match": now}
        )  # fmt: skip

    async def ready(self, **values: bool) -> None:
        r = await self.connect()
        assert r.status_code == 200, r.text
        r = await self.owner.http.post(f"{self.path}/test")
        assert await self.back(self.owner.http, r, self.someone()) == f"/o/{self.org.id}/settings"
        if values:
            assert (await self.change(**values)).status_code == 200

    def someone(self, name: str = "Robin", **claims: Any) -> dict[str, Any]:
        who = super().someone(name)
        first, last = who["name"].split()
        return {"sub": who["sub"], "email": who["email"], "firstName": first, "lastName": last} | (
            claims
        )

    async def back(
        self, http: httpx.AsyncClient, r: httpx.Response, person: dict[str, Any],
        *, by: SamlSystem | None = None, change: Change = lambda x: x, **answer: Any,
    ) -> str:  # fmt: skip
        """As a browser: over there, to Polis with the answer, and home."""
        assert r.status_code == 200, r.text
        saml = (await self.owner.http.get(self.path)).json()["saml"]
        said = {k: v for k, v in person.items() if k != "sub"}
        async with httpx.AsyncClient() as polis:
            r = await polis.get(r.json()["url"])
            assert r.is_redirect, r.text
            self.asked = r.headers["location"]
            form = (by or self.system).answer(
                self.asked, person["sub"],
                **{"audience": saml["entity_id"], "acs": saml["acs_url"]} | answer | said,
            )  # fmt: skip
            xml = base64.b64decode(form["SAMLResponse"]).decode()
            form["SAMLResponse"] = base64.b64encode(change(xml).encode()).decode()
            self.sent = form
            r = await polis.post(saml["acs_url"], data=form)
        assert r.headers["location"].startswith(f"{WEB}/v1/auth/callback/sso/{self.org.id}?"), (
            r.text
        )
        r = await http.get(r.headers["location"].removeprefix(WEB))
        assert r.status_code == 303, r.text
        return str(r.headers["location"].removeprefix(WEB))


@pytest.fixture
async def firm(world: World, monkeypatch: pytest.MonkeyPatch) -> SamlFirm:
    return await a_firm(world, monkeypatch)


async def a_firm(world: World, monkeypatch: pytest.MonkeyPatch) -> SamlFirm:
    async def yes(name: str, domain_id: UUID) -> bool:
        return True

    monkeypatch.setattr(joining, "has_record", yes)
    org = await world.org(f"saml-{uuid7()}")
    name = f"{uuid7()}.example"
    r = await org.owner.http.post(f"/v1/orgs/{org.id}/domains", json={"name": name})
    await org.owner.http.post(f"/v1/orgs/{org.id}/domains/{r.json()['id']}/verify")
    firm = SamlFirm(world, org, None, name)  # type: ignore[arg-type]
    firm.system = SamlSystem(f"idp.{name}")
    return firm


async def polis_has(firm: SamlFirm) -> list[str]:
    async with httpx.AsyncClient() as http:
        r = await http.get(
            f"{settings().saml_url}/api/v1/sso",
            params={"tenant": "stratum", "product": str(firm.org.id)},
            headers={"authorization": f"Api-Key {settings().saml_key}"},
        )
    return [c["idpMetadata"]["entityID"] for c in r.json()]


async def test_people_come_in_through_it(firm: SamlFirm) -> None:
    r = await firm.connect()
    now = r.json()["connection"]
    assert (now["kind"], now["issuer"], now["tested_at"]) == ("saml", firm.system.entity, None)
    assert now["certificate_until"]
    await firm.ready(required=True)
    http, robin = firm.world.browser(), firm.someone()
    assert await firm.arrive(http, robin) == "/here"
    me = (await http.get("/v1/me")).json()["user"]
    assert (me["name"], me["email"]) == ("Robin Vale", robin["email"])
    assert await firm.need(http) is None
    assert "ForceAuthn" not in SamlSystem.asked(firm.asked)[0]
    # The same person by their id over there, whatever their address is by now
    later = firm.world.browser()
    assert await firm.arrive(later, robin | {"email": f"new-{uuid7()}@{firm.domain}"}) == "/here"
    assert (await later.get("/v1/me")).json()["user"]["id"] == me["id"]
    assert "sso.saved" in [a for a, _ in await audited(firm.world, firm.org)]


async def test_signing_in_once_more_is_asked_of_the_other_system(firm: SamlFirm) -> None:
    await firm.ready()
    http, robin = firm.world.browser(), firm.someone()
    await firm.arrive(http, robin)
    r = await http.post(f"/v1/auth/sso/{firm.org.id}", json={"back": "/here", "again": True})
    assert await firm.back(http, r, robin) == "/here"
    assert 'ForceAuthn="true"' in SamlSystem.asked(firm.asked)[0]


@pytest.mark.parametrize(
    ("claims", "name"),
    [
        ({"displayName": "Robin of Firm"}, "Robin of Firm"),
        ({}, None),
    ],
)
async def test_people_named_by_their_address_alone(
    firm: SamlFirm, claims: dict[str, str], name: str | None
) -> None:
    await firm.ready()
    email = f"robin-{uuid7()}@{firm.domain}"
    http = firm.world.browser()
    assert await firm.arrive(http, {"sub": email} | claims) == "/here"
    me = (await http.get("/v1/me")).json()["user"]
    assert (me["email"], me["name"]) == (email, name or email.partition("@")[0])


async def test_ids_that_change_each_time(firm: SamlFirm) -> None:
    """Some systems do so unless told otherwise. The address at the firm's domain still counts."""
    await firm.ready()
    robin, seen = firm.someone(), set()
    for _ in range(2):
        http = firm.world.browser()
        body = {"email": f"x@{firm.domain}", "back": "/here"}
        r = await http.post("/v1/auth/sso", json=body)
        person = robin | {"sub": str(uuid7())}
        assert await firm.back(http, r, person, name_format=TRANSIENT) == "/here"
        seen.add((await http.get("/v1/me")).json()["user"]["id"])
    assert len(seen) == 1


def _unsigned(xml: str) -> str:
    return re.sub(r"<ds:Signature.*?</ds:Signature>", "", xml)


async def test_answers_that_do_not_count(
    firm: SamlFirm, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await firm.ready()
    other = await a_firm(world, monkeypatch)
    # Another organization that names its own system the same, which Polis has to keep apart
    other.system.entity = firm.system.entity
    await other.ready()
    boss = firm.someone("Boss")
    cases: list[tuple[str, dict[str, Any]]] = [
        ("sso_signature", {"by": other.system}),
        ("sso_signature", {"change": _unsigned}),
        ("sso_signature", {"change": lambda x: x.replace("Boss", "Bess")}),
        ("sso_audience", {"audience": "https://elsewhere.example"}),
        ("sso_clock", {"age": timedelta(hours=1)}),
    ]
    for code, how in cases:
        http = world.browser()
        r = await http.post("/v1/auth/sso", json={"email": f"x@{firm.domain}"})
        assert (await firm.back(http, r, boss, **how)).endswith(f"problem={code}"), code
        assert (await http.get("/v1/me")).status_code == 401
    # Right again, so it was not something else that kept them out
    assert await firm.arrive(world.browser(), boss) == "/here"


@pytest.mark.parametrize("inside", [True, False])
async def test_a_signed_answer_with_another_wrapped_around_it(firm: SamlFirm, inside: bool) -> None:
    await firm.ready()
    robin, boss = firm.someone(), firm.someone("Boss")

    def wrap(xml: str) -> str:
        real = re.findall(r"<saml:Assertion.*?</saml:Assertion>", xml)[0]
        forged = _unsigned(real).replace(' ID="_', ' ID="_f', 1)
        for key, value in robin.items():
            forged = forged.replace(value, boss[key])
        if inside:
            end = "</saml:Assertion>"
            return xml.replace(real, forged.replace(end, f"<saml:Advice>{real}</saml:Advice>{end}"))
        return xml.replace(real, forged + real)

    http = firm.world.browser()
    r = await http.post("/v1/auth/sso", json={"email": f"x@{firm.domain}", "back": "/here"})
    await firm.back(http, r, robin, change=wrap)
    me = await http.get("/v1/me")
    assert me.status_code == 401 or me.json()["user"]["email"] == robin["email"]


async def test_an_answer_works_once_and_only_when_asked_for(firm: SamlFirm) -> None:
    await firm.ready()
    saml = (await firm.owner.http.get(firm.path)).json()["saml"]
    await firm.arrive(firm.world.browser(), firm.someone())
    unasked = firm.sent | {"RelayState": ""}
    async with httpx.AsyncClient() as polis:
        for form in (firm.sent, unasked):
            r = await polis.post(saml["acs_url"], data=form)
            query = parse_qs(urlsplit(r.headers.get("location", "")).query)
            assert "code" not in query


async def test_a_new_certificate_keeps_everyone_and_another_system_starts_over(
    firm: SamlFirm,
) -> None:
    await firm.ready(required=True)
    robin = firm.someone()
    await firm.arrive(firm.world.browser(), robin)
    entity, old = firm.system.entity, firm.system
    firm.system = SamlSystem(f"idp.{firm.domain}")
    r = await firm.connect()
    assert (r.json()["connection"]["required"], bool(r.json()["connection"]["tested_at"])) == (
        True, True,
    )  # fmt: skip
    assert await firm.arrive(firm.world.browser(), robin) == "/here"
    http = firm.world.browser()
    r = await http.post("/v1/auth/sso", json={"email": f"x@{firm.domain}"})
    assert (await firm.back(http, r, robin, by=old)).endswith("problem=sso_signature")
    letter = (await letters(firm.world, firm.owner.email))[-1]
    assert letter.kind == "sso_changed"

    firm.system = SamlSystem(f"other.{firm.domain}")
    r = await firm.connect()
    assert (r.json()["connection"]["required"], r.json()["connection"]["tested_at"]) == (
        False, None,
    )  # fmt: skip
    assert await polis_has(firm) == [firm.system.entity] != [entity]
    assert (await firm.owner.http.delete(firm.path)).status_code == 204
    assert await polis_has(firm) == []


async def test_what_is_not_a_saml_system(firm: SamlFirm) -> None:
    it = firm.system
    no_certificate = re.sub(r"<KeyDescriptor.*?</KeyDescriptor>", "", it.metadata())
    for bad in (
        "hello", "<html><body>x</body></html>", no_certificate,
        it.metadata(login="javascript:alert(1)"), it.metadata(login="http://plain.example/login"),
        '<!DOCTYPE x [<!ENTITY a "aa">]><EntityDescriptor entityID="&a;"/>',
    ):  # fmt: skip
        r = await firm.connect(metadata=bad)
        assert (r.status_code, r.json()["code"]) == (422, "saml_metadata"), bad
    assert await polis_has(firm) == []
    assert (await firm.owner.http.get(firm.path)).json()["connection"] is None
    for both in ({}, {"metadata": "<x/>", "metadata_url": "https://a.example"}):
        r = await firm.owner.http.put(
            f"{firm.path}/saml", json=both, headers={"If-Match": '"0"'}
        )  # fmt: skip
        assert r.status_code == 422


async def test_metadata_from_an_address(firm: SamlFirm, monkeypatch: pytest.MonkeyPatch) -> None:
    for inside in ("http://169.254.169.254/latest", "https://10.0.0.7/metadata"):
        r = await firm.connect(metadata_url=inside)
        assert (r.status_code, r.json()["code"]) == (422, "sso_not_found")
    asked: list[str] = []

    async def fetch(url: str) -> bytes:
        asked.append(outside.check(url) and url)
        return firm.system.metadata().encode()

    monkeypatch.setattr("core.identity.sso_api.fetch", fetch)
    r = await firm.connect(metadata_url="https://idp.example/metadata")
    assert r.json()["connection"]["issuer"] == firm.system.entity
    assert asked == ["https://idp.example/metadata"]


async def test_two_owners_at_once(firm: SamlFirm) -> None:
    await firm.ready()
    r = await firm.owner.http.put(
        f"{firm.path}/saml", json={"metadata": SamlSystem(f"late.{firm.domain}").metadata()},
        headers={"If-Match": '"7"'},
    )  # fmt: skip
    assert r.status_code == 412
    assert await polis_has(firm) == [firm.system.entity]


async def test_where_polis_is_not_or_does_not_answer(
    firm: SamlFirm, monkeypatch: pytest.MonkeyPatch
) -> None:
    await firm.ready()
    monkeypatch.setattr(settings(), "saml_url", "http://127.0.0.1:9")
    r = await firm.connect()
    assert (r.status_code, r.json()["code"]) == (502, "saml_down")
    r = await firm.world.browser().post("/v1/auth/sso", json={"email": f"x@{firm.domain}"})
    assert (r.status_code, r.json()["code"]) == (502, "provider_failed")
    # Removing it does not wait for Polis
    assert (await firm.owner.http.delete(firm.path)).status_code == 204
    monkeypatch.setattr(Settings, "offers_saml", False)
    assert (await firm.owner.http.get(firm.path)).json()["saml"] is None
    assert (await firm.connect()).status_code == 404


async def test_from_saml_to_openid_connect(firm: SamlFirm, running: StandIn) -> None:
    await firm.ready(required=True)
    robin = firm.someone()
    await firm.arrive(firm.world.browser(), robin)
    running.issuer = running.base
    firm.it = running
    r = await Firm.connect(firm)
    now = r.json()["connection"]
    assert (now["kind"], now["required"], now["certificate_until"]) == ("oidc", False, None)
    assert await polis_has(firm) == []
