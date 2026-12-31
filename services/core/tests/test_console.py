"""The operator console: who gets in, what they can do, and what customers see of it."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import NameOID
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

from core.console import staff
from core.console.app import create_app
from core.console.store import Store
from core.identity.public import mail_address
from core.kit.config import settings
from core.kit.db import Database, Module
from core.kit.events import Relay
from core.kit.pulse import Pulse
from core.platform.exports import TAKINGS
from tests.authenticator import Authenticator
from tests.world import Org, World, said

HERE = "http://localhost:55175"
WHY = {"reason": "Ticket 4711, asked by phone"}
TELL = "We saw many sign-ins that do not look like yours."


@pytest.fixture(scope="session")
async def console() -> AsyncIterator[Any]:
    app = create_app()
    async with app.router.lifespan_context(app):
        yield app


def browser(app: Any) -> httpx.AsyncClient:
    raw = uuid7().bytes[-3:]
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=app, raise_app_exceptions=False, client=(f"10.{raw[0]}.{raw[1]}.{raw[2]}", 1)
        ),
        base_url="http://console.test",
        headers={"origin": HERE},
    )


async def invited(app: Any, email: str) -> str:
    link = await staff.invite(app.state.store, email, "Olu Operator")
    assert link.startswith(f"{HERE}/#/enrol/")
    return link.rpartition("/")[2]


async def enrol(http: httpx.AsyncClient, token: str, key: Authenticator) -> httpx.Response:
    begun = await http.post("/api/enrol", json={"token": token})
    if begun.status_code != 200:
        return begun
    step = begun.json()
    return await http.post(
        "/api/enrol/key",
        json={"token": token, "step": step["step"], "credential": key.create(step["options"])},
    )


async def sign_in(http: httpx.AsyncClient, key: Authenticator, **more: Any) -> httpx.Response:
    step = (await http.post("/api/sign-in")).json()
    key.count += 1
    return await http.post(
        "/api/sign-in/key",
        json=WHY | {"step": step["step"], "credential": key.use(step["options"])} | more,
    )


@pytest.fixture
async def olu(console: Any) -> httpx.AsyncClient:
    http, key = browser(console), Authenticator(origin=HERE)
    http.email = f"olu-{uuid7()}@stratum.test"  # type: ignore[attr-defined]
    http.key = key  # type: ignore[attr-defined]
    token = await invited(console, http.email)  # type: ignore[attr-defined]
    assert (await enrol(http, token, key)).status_code == 204
    r = await sign_in(http, key)
    assert r.status_code == 200, r.text
    return http


async def audited(world: World, org: Org, relay_engine: AsyncEngine) -> list[dict[str, Any]]:
    while await Relay(relay_engine).run_once():
        pass
    async with relay_engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT envelope->'data' AS d FROM events.event_log WHERE org_id = :o"
                " AND topic = 'audit.events' ORDER BY position"
            ),
            {"o": org.id},
        )
        return [r.d for r in rows]


async def mailed(world: World, email: str) -> list[Any]:
    async with world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        return list(
            await tx.all(
                "SELECT kind, params FROM identity.mail WHERE recipient = :e ORDER BY id", e=email
            )
        )


# --- who gets in --------------------------------------------------------------


async def test_nothing_is_open_without_signing_in(console: Any, world: World) -> None:
    http = browser(console)
    open_ones = {"/api/enrol", "/api/enrol/key", "/api/sign-in", "/api/sign-in/key"}
    seen = 0
    paths = console.openapi()["paths"]
    for path, methods in paths.items():
        if path in open_ones:
            continue
        for method in methods:
            r = await http.request(method, path.replace("{org_id}", str(world.a.id)), json={})
            assert r.status_code == 401, (method, path, r.text)
            seen += 1
    assert seen > 12
    # A customer's own session is worth nothing here, whatever they are over there
    http.cookies.update(world.a.owner.http.cookies)
    assert (await http.get("/api/organizations")).status_code == 401


async def test_the_public_api_knows_nothing_of_it(world: World) -> None:
    for path in ("/api/organizations", "/api/me", "/api/sign-in"):
        assert (await world.a.owner.http.get(path)).status_code == 404


async def test_only_the_console_can_read_what_it_keeps(db: Database) -> None:
    for module in Module:
        with pytest.raises(ProgrammingError, match="permission denied"):
            async with db.transaction(module, org_id=uuid7()) as tx:
                await tx.run("SELECT * FROM operator.staff")


async def test_the_console_cannot_read_content_or_secrets(console: Any) -> None:
    for query in (
        "SELECT * FROM work.task",
        "SELECT * FROM collaboration.comment",
        "SELECT * FROM identity.user_account",
        "SELECT * FROM identity.credential",
        "SELECT * FROM identity.sso",
        "SELECT envelope FROM events.held",
        "SELECT error FROM events.held",
        "UPDATE identity.organization SET plan = 'team'",
        "UPDATE operator.action SET reason = ''",
        "DELETE FROM operator.action",
    ):
        with pytest.raises(ProgrammingError, match="permission denied"):
            async with console.state.store.begin() as do:
                await do.run(query)


async def test_an_invitation_works_once(console: Any) -> None:
    http, email = browser(console), f"once-{uuid7()}@stratum.test"
    token = await invited(console, email)
    # Closing the browser's window costs nothing
    assert (await http.post("/api/enrol", json={"token": token})).status_code == 200
    assert (await enrol(http, token, Authenticator(origin=HERE))).status_code == 204
    r = await enrol(http, token, Authenticator(origin=HERE))
    assert (r.status_code, r.json()["code"]) == (410, "expired")


async def test_two_with_one_invitation_at_once(console: Any) -> None:
    token = await invited(console, f"race-{uuid7()}@stratum.test")
    found = await asyncio.gather(
        *(enrol(browser(console), token, Authenticator(origin=HERE)) for _ in range(5))
    )
    assert sorted(r.status_code for r in found) == [204, 410, 410, 410, 410]


async def test_an_old_invitation_is_refused(console: Any) -> None:
    token = await invited(console, f"late-{uuid7()}@stratum.test")
    with create_engine(settings().owner_database_url).begin() as conn:
        conn.execute(
            text("UPDATE operator.step SET expires_at = now() WHERE token_hash = :h"),
            {"h": staff._hash(token)},
        )
    assert (await enrol(browser(console), token, Authenticator(origin=HERE))).status_code == 410


async def test_a_new_key_ends_the_lost_one(console: Any, olu: Any) -> None:
    fresh = Authenticator(origin=HERE)
    token = await invited(console, olu.email)
    assert (await enrol(browser(console), token, fresh)).status_code == 204
    assert (await olu.get("/api/me")).status_code == 401
    assert (await sign_in(browser(console), olu.key)).status_code == 401
    assert (await sign_in(browser(console), fresh)).status_code == 200


async def test_wrong_keys(console: Any, olu: Any) -> None:
    unknown = Authenticator(origin=HERE)
    assert (await sign_in(browser(console), unknown)).status_code == 401
    elsewhere = Authenticator(origin="http://localhost:55173", id=olu.key.id, key=olu.key.key)
    elsewhere.count = 10
    assert (await sign_in(browser(console), elsewhere)).status_code == 401
    unchecked = Authenticator(origin=HERE, id=olu.key.id, key=olu.key.key, checks_person=False)
    unchecked.count = 10
    assert (await sign_in(browser(console), unchecked)).status_code == 401
    copied = Authenticator(origin=HERE, id=olu.key.id, key=olu.key.key)
    assert (await sign_in(browser(console), copied)).status_code == 401


async def test_a_step_works_once(console: Any, olu: Any) -> None:
    http = browser(console)
    step = (await http.post("/api/sign-in")).json()
    olu.key.count += 1
    body = WHY | {"step": step["step"], "credential": olu.key.use(step["options"])}
    assert (await http.post("/api/sign-in/key", json=body)).status_code == 200
    r = await browser(console).post("/api/sign-in/key", json=body)
    assert (r.status_code, r.json()["code"]) == (410, "expired")


async def test_a_reason_is_needed(console: Any, olu: Any, world: World) -> None:
    assert (await sign_in(browser(console), olu.key, reason="  because ")).status_code == 422
    for action in ("approve", "refuse", "suspend", "reopen", "ask", "look", "reset"):
        r = await olu.post(f"/api/organizations/{world.a.id}/{action}", json={"reason": "x"})
        assert r.status_code == 422, action


async def test_an_hour_and_no_more(console: Any, olu: Any) -> None:
    until = datetime.fromisoformat((await olu.get("/api/me")).json()["until"])
    left = until - datetime.now(UTC)
    assert timedelta(minutes=59) < left <= timedelta(hours=1)
    with create_engine(settings().owner_database_url).begin() as conn:
        conn.execute(
            text("UPDATE operator.session SET expires_at = now() WHERE token_hash = :h"),
            {"h": staff._hash(olu.cookies["operator"])},
        )
    assert (await olu.get("/api/me")).status_code == 401


async def test_ending_an_operator_works_at_once(console: Any, olu: Any) -> None:
    await staff.end(console.state.store, olu.email)
    assert (await olu.get("/api/me")).status_code == 401
    assert (await sign_in(browser(console), olu.key)).status_code == 401
    assert olu.email not in {r.email for r in await staff.listed(console.state.store)}


async def test_signing_out(olu: Any) -> None:
    token = olu.cookies["operator"]
    assert (await olu.post("/api/sign-out")).status_code == 204
    olu.cookies.set("operator", token)
    assert (await olu.get("/api/me")).status_code == 401


async def test_other_sites_cannot_use_it(olu: Any, world: World) -> None:
    r = await olu.post(
        f"/api/organizations/{world.b.id}/suspend", json=WHY | {"tell": TELL},
        headers={"origin": "http://localhost:55173"},
    )  # fmt: skip
    assert (r.status_code, r.json()["code"]) == (403, "wrong_origin")
    r = await olu.get("/api/me")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


async def test_a_synced_passkey_is_no_hardware_key(
    console: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    synced = Authenticator(origin=HERE)
    plain = synced._data
    monkeypatch.setattr(synced, "_data", lambda flags, more=b"": plain(flags | 0x18, more))
    token = await invited(console, f"synced-{uuid7()}@stratum.test")
    r = await enrol(browser(console), token, synced)
    assert (r.status_code, r.json()["code"]) == (422, "synced_key")
    monkeypatch.setattr(settings(), "console_takes_synced_keys", True)
    assert (await enrol(browser(console), token, synced)).status_code == 204


def _certificate(
    by: tuple[x509.Certificate, Any] | None, unit: str
) -> tuple[x509.Certificate, Any]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "SE"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Maker of keys"),
            x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, unit),
            x509.NameAttribute(NameOID.COMMON_NAME, unit),
        ]
    )
    at = datetime.now(UTC)
    made = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(by[0].subject if by else name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(at - timedelta(days=1))
        .not_valid_after(at + timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=by is None, path_length=None), critical=True)
        .sign(by[1] if by else key, SHA256())
    )
    return made, key


async def test_only_keys_of_the_makers_we_named(
    console: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A program can say that it is a hardware key. It cannot sign as its maker."""
    good, bad = _certificate(None, "Root"), _certificate(None, "Root")
    roots = tmp_path / "makers.pem"
    roots.write_bytes(good[0].public_bytes(Encoding.PEM))
    monkeypatch.setattr(settings(), "console_key_roots", str(roots))

    def made_by(root: tuple[x509.Certificate, Any]) -> tuple[bytes, Any]:
        cert, key = _certificate(root, "Authenticator Attestation")
        return cert.public_bytes(Encoding.DER), key

    token = await invited(console, f"maker-{uuid7()}@stratum.test")
    asked = (await browser(console).post("/api/enrol", json={"token": token})).json()["options"]
    assert asked["attestation"] == "direct"
    assert asked["authenticatorSelection"]["authenticatorAttachment"] == "cross-platform"
    for key in (
        Authenticator(origin=HERE),
        Authenticator(origin=HERE, signs_itself=True),
        Authenticator(origin=HERE, maker=made_by(bad)),
    ):
        r = await enrol(browser(console), token, key)
        assert (r.status_code, r.json()["code"]) == (401, "key_refused")
    good_one = Authenticator(origin=HERE, maker=made_by(good))
    assert (await enrol(browser(console), token, good_one)).status_code == 204


async def test_an_older_link_stops_with_a_newer_one(console: Any) -> None:
    email = f"twice-{uuid7()}@stratum.test"
    first, second = await invited(console, email), await invited(console, email)
    key = Authenticator(origin=HERE)
    assert (await enrol(browser(console), first, key)).status_code == 410
    third = await invited(console, email)
    assert (await enrol(browser(console), second, key)).status_code == 410
    assert (await enrol(browser(console), third, key)).status_code == 204


async def test_it_does_not_start_hosted_without_what_it_needs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings(), "env", "production")
    monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    with pytest.raises(RuntimeError, match="FORWARDED_ALLOW_IPS"):
        create_app()
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "127.0.0.1")
    with pytest.raises(RuntimeError, match="CORE_CONSOLE_KEY_ROOTS"):
        create_app()


# --- organizations ------------------------------------------------------------


async def test_finding_one(olu: Any, world: World) -> None:
    org = await world.org(f"Findable {uuid7()}")
    name = (await olu.get(f"/api/organizations/{org.id}")).json()["name"]
    for q in (name[4:].upper(), str(org.id), org.owner.email.upper()):
        found = (await olu.get("/api/organizations", params={"q": q})).json()
        assert [o["id"] for o in found] == [str(org.id)], q
    for q in ("%", "_____%", "no such firm"):
        assert (await olu.get("/api/organizations", params={"q": q})).json() == []
    r = await olu.get("/api/organizations", params={"q": name, "status": "suspended"})
    assert r.json() == []


async def test_the_page_of_one_shows_counts_and_no_content(olu: Any, world: World) -> None:
    r = await olu.get(f"/api/organizations/{world.a.id}")
    seen = r.json()
    assert seen["people"] >= 2
    assert seen["stored"] > 0
    assert [o["email"] for o in seen["owners"]] == [world.a.owner.email]
    for hidden in ("Website", "First", "Hidden", "Office days"):
        assert hidden not in r.text
    assert (await olu.get(f"/api/organizations/{uuid7()}")).status_code == 404


async def test_suspending_and_reopening(olu: Any, world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Suspect")
    path = f"/api/organizations/{org.id}"
    key = (
        await org.owner.http.post(f"{org.path}/api-keys", json={"name": "Robot", "days": 30})
    ).json()
    assert (await olu.post(f"{path}/suspend", json=WHY | {"tell": TELL})).status_code == 204
    r = await org.owner.http.get(f"{org.path}/projects")
    assert (r.status_code, r.json()["code"]) == (403, "suspended")
    # The person's other organizations and their account still open
    mine = (await org.owner.http.get("/v1/me")).json()["organizations"]
    assert [(o["id"], o["need"]) for o in mine] == [(str(org.id), "suspended")]
    robot = world.browser()
    robot.headers["authorization"] = f"Bearer {key['secret']}"
    assert (await robot.get(f"{org.path}/projects")).status_code == 403
    assert await mail_address(world.run, org.id, org.owner.id) is None
    last = (await mailed(world, org.owner.email))[-1]
    assert last.kind == "organization_suspended"
    assert last.params["why"] == TELL
    assert WHY["reason"] not in str(last.params)
    # Twice is a mistake, and both are in the log
    r = await olu.post(f"{path}/suspend", json=WHY | {"tell": TELL})
    assert (r.status_code, r.json()["code"]) == (409, "not_open")
    assert (await olu.post(f"{path}/reopen", json=WHY)).status_code == 204
    assert (await org.owner.http.get(f"{org.path}/projects")).status_code == 200
    assert (await mailed(world, org.owner.email))[-1].kind == "organization_reopened"
    acts = [d["action"] for d in await audited(world, org, relay_engine)]
    assert acts[-2:] == ["organization.suspended", "organization.reopened"]
    log = (await olu.get(path)).json()["done"]
    # That it was opened is written down as well, before anything of it is shown
    assert [d["action"] for d in log] == [
        "organization.opened", "organization.reopen", "organization.suspend.refused",
        "organization.suspend", "organization.suspend",
    ]  # fmt: skip
    assert {d["reason"] for d in log} == {WHY["reason"], None}


async def test_held_ones(olu: Any, world: World) -> None:
    async def held(name: str) -> tuple[Any, str]:
        who = await world.person(domain="mailinator.com")
        r = await who.http.post("/v1/orgs", json={"name": name})
        return who, r.json()["id"]

    who, good = await held("Good firm")
    first = (await olu.get("/api/organizations")).json()[0]
    assert first["status"] == "held"
    assert (await olu.post(f"/api/organizations/{good}/approve", json=WHY)).status_code == 204
    assert (await who.http.get(f"/v1/orgs/{good}/projects")).status_code == 200
    who, bad = await held("Bad firm")
    # What waits for a decision is not open, so it cannot be suspended
    r = await olu.post(f"/api/organizations/{bad}/suspend", json=WHY | {"tell": TELL})
    assert r.status_code == 409
    assert (await olu.post(f"/api/organizations/{bad}/refuse", json=WHY)).status_code == 204
    assert (await olu.post(f"/api/organizations/{bad}/approve", json=WHY)).status_code == 404
    assert (await who.http.get(f"/v1/orgs/{bad}/projects")).status_code == 404


async def test_limits(olu: Any, world: World, relay_engine: AsyncEngine) -> None:
    org = await world.org("Limited")
    path = f"/api/organizations/{org.id}"
    version = (await olu.get(path)).json()["version"]
    body = WHY | {"plan": "enterprise", "ends_at": None, "limits": {"people": 1}}
    assert (await olu.put(f"{path}/limits", json=body)).status_code == 428
    match = {"if-match": f'"{version}"'}
    assert (await olu.put(f"{path}/limits", json=body, headers=match)).status_code == 204
    r = await olu.put(f"{path}/limits", json=body, headers=match)
    assert r.status_code == 412
    now = (await olu.get(path)).json()
    assert (now["plan"], now["limits"], now["ends_at"]) == ("enterprise", {"people": 1}, None)
    r = await org.owner.http.post(
        f"{org.path}/invitations", json={"email": f"{uuid7()}@example.test", "role": "member"}
    )
    assert (r.status_code, r.json()["code"]) == (402, "limit_reached")
    last = (await audited(world, org, relay_engine))[-1]
    assert last["action"] == "plan.changed"
    assert last["detail"]["room_for_people"] == "1"
    match = {"if-match": f'"{now["version"]}"'}
    for wrong, code in (
        ({"plan": "team"}, "paid_plan"),
        ({"plan": "trial", "ends_at": None}, "trial_ends"),
    ):
        r = await olu.put(f"{path}/limits", json=body | wrong, headers=match)
        assert (r.status_code, r.json()["code"]) == (422, code)
    for limits in ({"people": -1}, {"rockets": 3}):
        r = await olu.put(f"{path}/limits", json=body | {"limits": limits}, headers=match)
        assert r.status_code == 422


async def test_helping_an_owner_back_in(olu: Any, world: World) -> None:
    org = await world.org("Locked out")
    path = f"/api/organizations/{org.id}"
    who = WHY | {"user_id": str(org.owner.id)}
    assert (await olu.post(f"{path}/reset", json=who)).status_code == 204
    assert (await mailed(world, org.owner.email))[-1].kind == "account_reset"
    r = await olu.post(f"{path}/unlock", json=who)
    assert (r.status_code, r.json()["code"]) == (409, "not_locked")
    member = await world.person()
    await world.add(org, member)
    # Others have someone inside to help them
    for stranger in (member.id, world.b.owner.id):
        r = await olu.post(f"{path}/reset", json=WHY | {"user_id": str(stranger)})
        assert r.status_code == 404


# --- content ------------------------------------------------------------------


async def look(olu: Any, org: Org, table: str = "tasks", **more: Any) -> httpx.Response:
    r: httpx.Response = await olu.post(
        f"/api/organizations/{org.id}/look", json=WHY | {"table": table} | more
    )
    return r


async def test_content_needs_an_owner_to_allow_it(
    olu: Any, world: World, relay_engine: AsyncEngine
) -> None:
    org = await world.org("Private matters")
    r = await look(olu, org)
    assert (r.status_code, r.json()["code"]) == (403, "not_allowed")
    r = await olu.post(f"/api/organizations/{org.id}/ask", json=WHY | {"tell": TELL})
    assert r.status_code == 204
    assert (await mailed(world, org.owner.email))[-1].kind == "support_asked"
    r = await olu.post(f"/api/organizations/{org.id}/ask", json=WHY | {"tell": TELL})
    assert r.status_code == 429
    assert (await look(olu, org)).status_code == 403

    r = await org.owner.http.post(f"{org.path}/support-access", json={"hours": 2})
    assert r.status_code == 201, r.text
    assert (await mailed(world, org.owner.email))[-1].kind == "support_allowed"
    r = await look(olu, org)
    assert r.status_code == 200, r.text
    titles = [row[r.json()["columns"].index("title")] for row in r.json()["rows"]]
    assert "First" in titles
    # Only this one. Not `world.b`, which other tests may have allowed it
    assert (await look(olu, await world.org("Not asked"))).status_code == 403
    looked = [d for d in await audited(world, org, relay_engine) if d["action"] == "support.looked"]
    assert [d["detail"] for d in looked] == [{"table": "tasks"}]

    assert (await org.owner.http.delete(f"{org.path}/support-access")).status_code == 204
    assert (await look(olu, org)).status_code == 403
    r = await org.owner.http.get(f"{org.path}/support-access")
    assert (r.status_code, r.json()) == (200, None)
    # Refused looks are in our log, not in theirs, because nothing was seen
    log = (await olu.get(f"/api/organizations/{org.id}")).json()["done"]
    assert sum(d["action"] == "content.look" for d in log) == 4


async def test_suspending_ends_it_too(olu: Any, world: World) -> None:
    """Its owners cannot reach the button any more."""
    org = await world.org("Shut")
    r = await org.owner.http.post(f"{org.path}/support-access", json={"hours": 2})
    assert r.status_code == 201
    assert (await look(olu, org)).status_code == 200
    path = f"/api/organizations/{org.id}"
    assert (await olu.post(f"{path}/suspend", json=WHY | {"tell": TELL})).status_code == 204
    r = await look(olu, org)
    assert (r.status_code, r.json()["code"]) == (403, "not_allowed")
    assert (await olu.post(f"{path}/reopen", json=WHY)).status_code == 204
    assert (await look(olu, org)).status_code == 403


async def test_what_is_looked_up_is_written_down(olu: Any, world: World) -> None:
    org = await world.org("Curiosity")
    for _ in range(2):
        await olu.get(f"/api/organizations/{org.id}")
    q = {"q": org.owner.email}
    assert len((await olu.get("/api/organizations", params=q)).json()) == 1
    log = [(d["action"], d["detail"]) for d in (await olu.get("/api/log")).json()]
    assert log[0] == ("organizations.searched", {"q": "example.test"})
    assert [a for a, _ in log[:3]].count("organization.opened") == 1
    assert org.owner.email not in str(log)


async def test_other_people_than_owners_are_nobodys_business(console: Any, world: World) -> None:
    member = await world.join(world.a)
    async with console.state.store.begin() as do:
        rows = await do.all("SELECT email FROM identity.user_account")
    seen = {r.email for r in rows}
    assert world.a.owner.email in seen
    assert member.email not in seen


async def test_it_ends_by_itself(olu: Any, world: World) -> None:
    org = await world.org("Forgetful")
    at = f"{org.path}/support-access"
    assert (await org.owner.http.post(at, json={"hours": 24})).status_code == 201
    r = await org.owner.http.post(at, json={"hours": 1})
    assert (r.status_code, r.json()["code"]) == (409, "already_allowed")
    with create_engine(settings().owner_database_url).begin() as conn:
        conn.execute(text("SET LOCAL row_security = off"))
        conn.execute(text("ALTER TABLE platform.support_access NO FORCE ROW LEVEL SECURITY"))
        conn.execute(
            text(
                "UPDATE platform.support_access SET allowed_at = now() - interval '2 hours',"
                " ends_at = now() - interval '1 second' WHERE org_id = :o"
            ),
            {"o": org.id},
        )
        conn.execute(text("ALTER TABLE platform.support_access FORCE ROW LEVEL SECURITY"))
    assert (await look(olu, org)).status_code == 403
    assert (await org.owner.http.delete(at)).status_code == 404
    assert (await org.owner.http.post(at, json={"hours": 1})).status_code == 201


async def test_only_owners_allow_it_and_only_for_a_day(world: World) -> None:
    org = await world.org("Careful")
    at = f"{org.path}/support-access"
    for hours in (0, 25):
        assert (await org.owner.http.post(at, json={"hours": hours})).status_code == 422
    admin, member = await world.person(), await world.person()
    await world.add(org, admin, "administrator")
    await world.add(org, member)
    r = await admin.http.post(at, json={"hours": 1})
    assert (r.status_code, r.json()["code"]) == (403, "owners_only")
    assert (await org.owner.http.post(at, json={"hours": 1})).status_code == 201
    # An administrator sees it and can close the door, a member neither
    assert (await admin.http.get(at)).json()["allowed_by"] == str(org.owner.id)
    assert (await member.http.get(at)).status_code in (403, 404)
    assert (await member.http.delete(at)).status_code in (403, 404)
    assert (await admin.http.delete(at)).status_code == 204


async def test_every_table_can_be_looked_at_page_by_page(olu: Any, world: World) -> None:
    org = await world.org("Many tables")
    task = {"project_id": org.project["id"]}
    for i in range(60):
        r = await org.owner.http.post(f"{org.path}/tasks", json=task | {"title": f"Task {i}"})
        assert r.status_code == 201
    r = await org.owner.http.post(
        f"{org.path}/comments", json={"task_id": org.task["id"], "body": said("Plain words")}
    )
    assert r.status_code == 201
    await org.owner.http.post(f"{org.path}/support-access", json={"hours": 1})
    names = [t["name"] for t in (await olu.get(f"/api/organizations/{org.id}/tables")).json()]
    assert len(names) == sum(len(t.tables) for t in TAKINGS)
    for name in names:
        r = await look(olu, org, name)
        assert r.status_code == 200, (name, r.text)
        after = r.json()["after"]
        if after:
            r = await look(olu, org, name, after=after)
            assert r.status_code == 200, (name, r.text)
    first = (await look(olu, org)).json()
    second = (await look(olu, org, after=first["after"])).json()
    ids = [row[0] for row in first["rows"] + second["rows"]]
    assert len(first["rows"]) == 50
    assert len(set(ids)) == len(ids) >= 61
    assert "Plain words" in str((await look(olu, org, "comments")).json()["rows"])
    assert (await look(olu, org, "passwords")).status_code == 404
    assert (await look(olu, org, after=["a", "b"])).status_code == 422
    assert (await look(olu, org, after=["nonsense"])).status_code in (400, 422)


async def test_ending_waits_for_a_look_under_way(olu: Any, world: World) -> None:
    """So whoever ended it knows that nothing is shown after."""
    org = await world.org("Racing")
    at = f"{org.path}/support-access"
    for _ in range(5):
        assert (await org.owner.http.post(at, json={"hours": 1})).status_code == 201
        looks = [asyncio.create_task(look(olu, org)) for _ in range(4)]
        assert (await org.owner.http.delete(at)).status_code == 204
        assert (await look(olu, org)).status_code == 403
        assert {r.status_code for r in await asyncio.gather(*looks)} <= {200, 403}


# --- the system ---------------------------------------------------------------


async def test_health(olu: Any, relay_engine: AsyncEngine) -> None:
    # What a test of the AI worker left behind
    await Pulse(relay_engine, "ai").begin()
    pulse = Pulse(relay_engine, "background")
    await pulse.begin()
    await pulse.ran("sweeping", 60)
    await pulse.failed("mopping", 60, ValueError("the floor of Mrs Jones"))
    r = await olu.get("/api/health")
    seen = r.json()
    assert seen["good"] is False
    jobs = {j["name"]: j for j in seen["jobs"]}
    assert (jobs["sweeping"]["error"], jobs["sweeping"]["silent"]) == (None, False)
    assert jobs["mopping"]["error"] == "ValueError"
    assert "Jones" not in r.text
    await pulse.ran("mopping", 60)
    jobs = {j["name"]: j for j in (await olu.get("/api/health")).json()["jobs"]}
    assert jobs["mopping"]["failed_at"] is None
    with create_engine(settings().owner_database_url).begin() as conn:
        conn.execute(text("UPDATE events.job SET ran_at = now() - interval '10 minutes'"))
    assert all(j["silent"] for j in (await olu.get("/api/health")).json()["jobs"])


async def test_the_log_goes_back(olu: Any, world: World) -> None:
    first = (await olu.get("/api/log")).json()
    assert first[0]["action"] == "operator.signed_in"
    assert first[0]["by"] == "Olu Operator"
    before = (await olu.get("/api/log", params={"before": first[0]["id"]})).json()
    assert before[0]["id"] == first[1]["id"]
    assert UUID(before[0]["id"]) < UUID(first[0]["id"])


async def test_store_closes() -> None:
    store = Store()
    async with store.begin() as do:
        assert (await do.one("SELECT 1 AS one")).one == 1  # type: ignore[union-attr]
    await store.close()


async def test_ai_is_opened_and_stopped(olu: Any, world: World) -> None:
    org, other = await world.org("First to try"), await world.org("Waits")
    page = f"/api/organizations/{org.id}"

    async def ai_of(o: Org) -> tuple[bool, bool]:
        ai = (await olu.get(f"/api/organizations/{o.id}")).json()["ai"]
        return ai["open"], ai["on"]

    async def do(path: str, want: int = 204) -> Any:
        r = await olu.post(path, json=WHY)
        assert r.status_code == want, r.text
        return r

    assert (await olu.get("/api/ai")).json()["stopped"] is True
    assert (await olu.post("/api/ai/open", json={})).status_code == 422
    # One first. Twice is as good as once
    await do(f"{page}/ai/let-in")
    await do(f"{page}/ai/let-in")
    now = (await olu.get("/api/ai")).json()
    assert (now["stopped"], now["let_in"]) == (True, [{"id": str(org.id), "name": "First to try"}])
    r = await org.owner.http.patch(
        f"{org.path}/ai/setting", json={"on": True}, headers={"If-Match": '"0"'}
    )
    assert r.status_code == 200, r.text
    assert (await ai_of(org), await ai_of(other)) == ((True, True), (False, False))
    await do(f"{page}/ai/take-out")
    # What its administrators chose is theirs
    assert await ai_of(org) == (False, True)

    await do("/api/ai/open")
    assert (await ai_of(org), await ai_of(other)) == ((True, True), (True, False))
    assert (await do(f"{page}/ai/let-in", 409)).json()["code"] == "ai_open"
    # A stop is for everyone, whoever had been let in before
    await do("/api/ai/stop")
    await do(f"{page}/ai/let-in")
    await do("/api/ai/stop")
    now = (await olu.get("/api/ai")).json()
    assert (now["stopped"], now["let_in"]) == (True, [])
    assert await ai_of(org) == (False, True)
    await do(f"/api/organizations/{uuid7()}/ai/let-in", 404)

    log = (await olu.get("/api/log")).json()
    ours = [(x["action"], x["reason"]) for x in log if x["action"].startswith("ai.")]
    assert [a for a, _ in ours[:3]] == ["ai.stop", "ai.let_in", "ai.stop"]
    assert {why for _, why in ours} == {WHY["reason"]}
    # Whoever was in when it stopped can be let in again
    assert next(x for x in log if x["action"] == "ai.stop")["detail"] == {"were_in": [str(org.id)]}
