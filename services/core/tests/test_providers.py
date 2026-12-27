"""Google and Microsoft, played by a stand-in that signs its own tokens."""

import asyncio
import base64
import hashlib
import secrets
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid7

import httpx
import jwt
import pytest
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from core.identity import providers
from core.kit.config import settings
from tests.world import Person, World, letters, newest

WEB = "http://localhost:55173"


@dataclass
class StandIn:
    base: str = ""
    key: rsa.RSAPrivateKey = field(
        default_factory=lambda: rsa.generate_private_key(public_exponent=65537, key_size=2048)
    )
    kid: str = "one"
    issuer: str = ""
    ways: list[str] = field(default_factory=lambda: ["client_secret_post"])
    # code -> (the request the browser was sent with, the person who signed in)
    waiting: dict[str, tuple[dict[str, str], dict[str, Any]]] = field(default_factory=dict)

    def app(self) -> FastAPI:
        app = FastAPI()

        @app.get("/.well-known/openid-configuration")
        async def about() -> dict[str, Any]:
            return {
                "issuer": self.issuer,
                "authorization_endpoint": f"{self.base}/authorize",
                "token_endpoint": f"{self.base}/token",
                "jwks_uri": f"{self.base}/keys",
                "token_endpoint_auth_methods_supported": self.ways,
            }

        @app.get("/keys")
        async def keys() -> dict[str, Any]:
            public = jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
            return {"keys": [public | {"kid": self.kid, "use": "sig", "alg": "RS256"}]}

        @app.post("/token")
        async def token(request: Request) -> JSONResponse:
            form = parse_qs((await request.body()).decode())
            asked, person = self.waiting.pop(form["code"][0], ({}, {}))
            proof = hashlib.sha256(form["code_verifier"][0].encode()).digest()
            secret = form.get("client_secret", [""])[0]
            if basic := request.headers.get("authorization"):
                secret = base64.b64decode(basic.split()[1]).decode().partition(":")[2]
            ok = (
                asked
                and secret == "stand-in-secret"
                and form["redirect_uri"] == [asked["redirect_uri"]]
                and base64.urlsafe_b64encode(proof).decode().rstrip("=") == asked["code_challenge"]
            )
            if not ok:
                return JSONResponse({"error": "invalid_grant"}, 400)
            now = int(time.time())
            claims = {
                "iss": self.issuer.replace("{tenantid}", str(person.get("tid"))),
                "aud": asked["client_id"],
                "iat": now,
                "exp": now + 300,
                "nonce": asked["nonce"],
            } | person
            signed = jwt.encode(claims, self.key, "RS256", headers={"kid": self.kid})
            return JSONResponse({"id_token": signed, "access_token": "x"})

        return app


@pytest.fixture(scope="module")
async def running() -> AsyncIterator[StandIn]:
    it = StandIn()
    server = uvicorn.Server(uvicorn.Config(it.app(), port=0, log_level="error"))
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110
        await asyncio.sleep(0.01)
    it.base = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    yield it
    server.should_exit = True
    await task


@pytest.fixture(params=["google", "microsoft"])
def provider(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture
def stand_in(running: StandIn, provider: str, monkeypatch: pytest.MonkeyPatch) -> StandIn:
    running.issuer = running.base + ("/{tenantid}/v2.0" if provider == "microsoft" else "")
    monkeypatch.setattr("core.identity.providers._made", {})
    for name, value in (("id", "stand-in"), ("secret", "stand-in-secret")):
        monkeypatch.setattr(settings(), f"{provider}_client_{name}", value)
    monkeypatch.setattr(settings(), f"{provider}_issuer", running.base)
    return running


def someone(provider: str, email: str | None = None, **claims: Any) -> dict[str, Any]:
    email = email or f"{uuid7()}@example.test"
    who = {"sub": secrets.token_hex(8), "email": email, "name": "Robin Vale"}
    if provider == "google":
        # A company account: Google runs the domain, so it answers for the address
        return who | {"email_verified": True, "hd": email.rpartition("@")[2]} | claims
    return who | {"tid": str(uuid7()), "oid": str(uuid7())} | claims


async def visit(
    http: httpx.AsyncClient, it: StandIn, provider: str, person: dict[str, Any],
    *, finish_in: httpx.AsyncClient | None = None, **body: str,
) -> str:  # fmt: skip
    """Press the button, sign in over there, come back. Returns the page the browser lands on."""
    r = await http.post(f"/v1/auth/provider/{provider}", json=body)
    assert r.status_code == 200, r.text
    asked = {k: v[0] for k, v in parse_qs(urlsplit(r.json()["url"]).query).items()}
    assert asked["redirect_uri"] == f"{WEB}/v1/auth/callback/{provider}"
    code = secrets.token_hex(8)
    it.waiting[code] = (asked, person)
    r = await (finish_in or http).get(
        f"/v1/auth/callback/{provider}", params={"state": asked["state"], "code": code}
    )
    assert r.status_code == 303, r.text
    assert r.headers["location"].startswith(WEB + "/")
    return str(r.headers["location"].removeprefix(WEB))


async def signed_up(
    world: World, it: StandIn, provider: str, person: dict[str, Any]
) -> httpx.AsyncClient:
    http = world.browser()
    page = await visit(http, it, provider, person)
    if provider == "google":
        token = page.removeprefix("/start#")
    else:
        assert page == "/check-email"
        token = (await newest(world, person["email"], "sign_up")).token
    r = await http.post("/v1/auth/enrol", json={"token": token})
    assert (r.json()["provider"], r.json()["name"]) == (provider, "Robin Vale")
    r = await http.post("/v1/auth/enrol/provider", json={"token": token, "name": "Robin"})
    assert r.status_code == 200, r.text
    return http


async def test_signing_up_and_in(world: World, stand_in: StandIn, provider: str) -> None:
    person = someone(provider)
    http = await signed_up(world, stand_in, provider, person)
    me = (await http.get("/v1/me")).json()
    assert (me["user"]["email"], me["strong"]) == (person["email"], False)

    again = world.browser()
    # They changed their address over there. It is still them.
    moved = person | {"email": f"{uuid7()}@example.test"}
    assert await visit(again, stand_in, provider, moved, back="/account") == "/account"
    assert (await again.get("/v1/me")).json()["user"]["id"] == me["user"]["id"]


async def test_the_same_email_never_opens_an_existing_account(
    world: World, stand_in: StandIn, provider: str
) -> None:
    _, email = await world.account()
    http = world.browser()
    page = await visit(http, stand_in, provider, someone(provider, email.upper()))
    if provider == "google":
        assert page == "/sign-in?problem=sign_in_first"
    else:
        assert page == "/check-email"
        assert (await letters(world, email))[-1].kind == "already_registered"
    assert (await http.get("/v1/me")).status_code == 401


async def test_an_unproven_email_must_be_confirmed(
    world: World, stand_in: StandIn, provider: str
) -> None:
    """Otherwise anyone could register someone else's address through their own tenant."""
    person = someone(provider)
    if provider == "google":
        del person["hd"]  # A private account that once proved a work address, perhaps long ago
    http = world.browser()
    assert await visit(http, stand_in, provider, person) == "/check-email"
    assert (await http.get("/v1/me")).status_code == 401
    token = (await newest(world, person["email"], "sign_up")).token
    # The owner of the address opens the link in their own browser: the stranger's provider
    # account must not end up attached to what they create
    owner = world.browser()
    for path, body in (("", {}), ("/provider", {"name": "Robin"})):
        r = await owner.post(f"/v1/auth/enrol{path}", json={"token": token} | body)
        assert (r.status_code, r.json()["code"]) == (409, "other_browser")


async def add(world: World, it: StandIn, provider: str, who: Person, person: dict[str, Any]) -> str:
    return await visit(who.http, it, provider, person, purpose="link", back="/account")


async def test_adding_to_an_account(world: World, stand_in: StandIn, provider: str) -> None:
    who, person = await world.person(), someone(provider)
    assert await add(world, stand_in, provider, who, person) == "/account"
    http = world.browser()
    assert await visit(http, stand_in, provider, person) == "/"
    assert (await http.get("/v1/me")).json()["user"]["id"] == str(who.id)

    other = await world.person()
    assert (await add(world, stand_in, provider, other, person)).endswith("problem=method_in_use")


async def test_adding_needs_a_recent_sign_in_and_the_same_person(
    world: World, stand_in: StandIn, provider: str
) -> None:
    r = await world.browser().post(f"/v1/auth/provider/{provider}", json={"purpose": "link"})
    assert r.status_code == 401
    who, other, person = await world.person(), await world.person(), someone(provider)
    r = await who.http.post(f"/v1/auth/provider/{provider}", json={"purpose": "link"})
    # Started by one person, finished in a browser that has someone else signed in
    state = parse_qs(urlsplit(r.json()["url"]).query)["state"][0]
    r = await other.http.get(f"/v1/auth/callback/{provider}", params={"state": state, "code": "x"})
    assert r.headers["location"] == f"{WEB}/sign-in?problem=expired"
    # The same browser, but the person changed in between
    r = await who.http.post(f"/v1/auth/provider/{provider}", json={"purpose": "link"})
    asked = {k: v[0] for k, v in parse_qs(urlsplit(r.json()["url"]).query).items()}
    stand_in.waiting["later"] = (asked, person)
    who.http.cookies.set("access", other.http.cookies["access"], domain="core.test")
    r = await who.http.get(
        f"/v1/auth/callback/{provider}", params={"state": asked["state"], "code": "later"}
    )
    assert r.headers["location"].endswith("problem=other_person")


@pytest.mark.parametrize(
    ("claims", "proven"),
    [
        ({"email": "a@gmail.com", "email_verified": True}, True),
        ({"email": "a@gmail.com"}, False),
        ({"email": "a@firm.test", "email_verified": True}, False),
        ({"email": "a@firm.test", "email_verified": True, "hd": "firm.test"}, True),
        ({"email": "a@firm.test", "email_verified": True, "hd": "other.test"}, False),
        ({"email_verified": True}, False),
    ],
)
def test_which_addresses_google_can_answer_for(claims: dict[str, Any], proven: bool) -> None:
    read = providers.Provider("google", "id", "secret", "https://issuer.test")._read
    assert read({"sub": "1"} | claims).email_proven is proven


async def test_it_does_not_stand_in_for_a_passkey_or_password(
    world: World, stand_in: StandIn, provider: str
) -> None:
    """The browser may still be signed in over there, so it would confirm for anyone."""
    who = await world.person()
    r = await who.http.post(f"/v1/auth/provider/{provider}", json={"purpose": "confirm"})
    assert (r.status_code, r.json()["code"]) == (409, "use_your_own")


async def test_confirming(world: World, stand_in: StandIn, provider: str) -> None:
    person = someone(provider)
    http = await signed_up(world, stand_in, provider, person)
    who = Person(UUID((await http.get("/v1/me")).json()["user"]["id"]), person["email"], http)
    before = who.session_id
    page = await visit(who.http, stand_in, provider, person, purpose="confirm", back="/account")
    assert (page, who.session_id) == ("/account", before)
    stranger = someone(provider)
    page = await visit(who.http, stand_in, provider, stranger, purpose="confirm", back="/account")
    assert page == "/account?problem=other_person"


async def test_adding_needs_the_second_factor_too(
    world: World, stand_in: StandIn, provider: str
) -> None:
    weak = await world.signed_in(*await world.account(), methods=("google",))
    r = await weak.http.post(f"/v1/auth/provider/{provider}", json={"purpose": "link"})
    assert (r.status_code, r.json()["code"]) == (403, "second_factor_first")


async def test_a_sign_in_begun_elsewhere_cannot_be_finished_here(
    world: World, stand_in: StandIn, provider: str
) -> None:
    """Someone could otherwise sign a stranger in to the attacker's account."""
    victim = world.browser()
    page = await visit(world.browser(), stand_in, provider, someone(provider), finish_in=victim)
    assert page == "/sign-in?problem=expired"


@pytest.mark.parametrize(
    "wrong",
    [
        {"nonce": "another"},
        {"aud": "another-app"},
        {"iss": "https://evil.example"},
        {"exp": 1_000_000_000},
    ],
)
async def test_bad_tokens_are_refused(
    world: World, stand_in: StandIn, provider: str, wrong: dict[str, Any]
) -> None:
    page = await visit(world.browser(), stand_in, provider, someone(provider) | wrong)
    assert page == "/sign-in?problem=provider_failed"


async def test_a_token_signed_by_someone_else(
    world: World, stand_in: StandIn, provider: str
) -> None:
    http, person = world.browser(), someone(provider)
    await visit(http, stand_in, provider, person)  # Loads the real keys
    real = stand_in.key
    stand_in.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    try:
        page = await visit(http, stand_in, provider, person)
    finally:
        stand_in.key = real
    assert page == "/sign-in?problem=provider_failed"


async def test_cancelling_and_returning_twice(
    world: World, stand_in: StandIn, provider: str
) -> None:
    http = world.browser()
    r = await http.post(f"/v1/auth/provider/{provider}", json={})
    state = parse_qs(urlsplit(r.json()["url"]).query)["state"][0]
    path, params = f"/v1/auth/callback/{provider}", {"state": state, "error": "access_denied"}
    r = await http.get(path, params=params)
    assert r.headers["location"] == f"{WEB}/sign-in?problem=provider_cancelled"
    r = await http.get(path, params=params)
    assert r.headers["location"] == f"{WEB}/sign-in?problem=expired"


@pytest.mark.parametrize("back", ["//evil.example", "https://evil.example", "/\\evil.example",
                                  "javascript:alert(1)"])  # fmt: skip
async def test_it_only_returns_to_our_own_pages(
    world: World, stand_in: StandIn, provider: str, back: str
) -> None:
    r = await world.browser().post(f"/v1/auth/provider/{provider}", json={"back": back})
    assert r.status_code == 422


async def test_only_configured_providers_are_offered(world: World) -> None:
    http = world.browser()
    assert (await http.get("/v1/auth/providers")).json() == []
    assert (await http.post("/v1/auth/provider/google", json={})).status_code == 404
