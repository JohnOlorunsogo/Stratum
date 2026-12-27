"""The app on a phone: how it gets a session of its own, and how it keeps it."""

import base64
import hashlib
from typing import Any
from uuid import uuid7

import httpx
import pytest

from core.identity import phones
from tests.test_sessions import age
from tests.world import Person, World, letters

VERIFIER = "correct-horse-battery-staple-and-some-more-of-it"
IPHONE = "Stratum/1.0 (iPhone; iOS 27.0)"


def challenge(verifier: str = VERIFIER) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode()[:43]


async def allow(who: Person, verifier: str = VERIFIER) -> str:
    r = await who.http.post("/v1/auth/phone-codes", json={"challenge": challenge(verifier)})
    assert r.status_code == 201, r.text
    code: str = r.json()["code"]
    return code


async def exchange(world: World, code: str, verifier: str = VERIFIER) -> httpx.Response:
    async with world.browser() as http:
        return await http.post(
            "/v1/auth/phone-sessions", json={"code": code, "verifier": verifier},
            headers={"user-agent": IPHONE},
        )  # fmt: skip


async def phone(world: World, who: Person) -> tuple[httpx.AsyncClient, Any]:
    """The same person, in the app."""
    r = await exchange(world, await allow(who))
    assert r.status_code == 201, r.text
    http = world.browser()
    http.headers["authorization"] = f"Bearer {r.json()['access']}"
    return http, r.json()


async def again(http: httpx.AsyncClient, refresh: str, attempt: str) -> httpx.Response:
    return await http.post(
        "/v1/auth/phone-sessions/refresh", json={"refresh": refresh, "attempt": attempt}
    )


async def test_a_phone_gets_a_session_of_its_own(world: World) -> None:
    who = await world.join(world.a)
    http, tokens = await phone(world, who)
    assert tokens["expires_in"] == 600
    assert not http.cookies
    assert (await http.get("/v1/me")).json()["user"]["email"] == who.email
    assert (await http.get(f"{world.a.path}/projects")).status_code == 200
    listed = (await who.http.get("/v1/me/sessions")).json()
    assert {s["device"] for s in listed} >= {"Stratum app on iPhone"}
    [app] = [s for s in listed if s["device"].startswith("Stratum")]
    assert (await who.http.delete(f"/v1/me/sessions/{app['id']}")).status_code == 204
    assert (await http.get("/v1/me")).status_code == 401


async def test_only_the_app_that_asked_can_use_the_code(world: World) -> None:
    who = await world.person()
    code = await allow(who)
    r = await exchange(world, code, "another-app-that-saw-the-code-go-by-on-its-way")
    assert (r.status_code, r.json()["code"]) == (401, "not_your_code")
    assert (await exchange(world, code)).status_code == 201
    # Once only
    assert (await exchange(world, code)).status_code == 410


async def test_guessing_the_secret_ends_the_code(world: World) -> None:
    code = await allow(await world.person())
    for n in range(5):
        r = await exchange(world, code, f"guess-number-{n}-of-the-secret-that-the-app-keeps")
        assert r.status_code == 401
    assert (await exchange(world, code)).status_code == 410


async def test_a_code_dies_with_the_session_that_allowed_it(world: World) -> None:
    who = await world.person()
    code = await allow(who)
    assert (await who.http.post("/v1/auth/sign-out")).status_code == 204
    assert (await exchange(world, code)).status_code == 410


async def test_a_phone_must_be_allowed_by_someone_who_just_signed_in(world: World) -> None:
    who = await world.person()
    await age(world, who.session_id, confirmed_at="11 minutes")
    r = await who.http.post("/v1/auth/phone-codes", json={"challenge": challenge()})
    assert r.status_code == 403
    async with world.browser() as http:
        r = await http.post("/v1/auth/phone-codes", json={"challenge": challenge()})
        assert r.status_code == 401


async def test_a_lost_reply_can_be_asked_for_again(world: World) -> None:
    http, tokens = await phone(world, await world.person())
    attempt = str(uuid7())
    first = await again(http, tokens["refresh"], attempt)
    assert first.status_code == 200
    # Much later, as when the phone was in a pocket meanwhile
    second = await again(http, tokens["refresh"], attempt)
    assert second.json()["refresh"] == first.json()["refresh"]
    third = await again(http, second.json()["refresh"], str(uuid7()))
    assert third.status_code == 200


async def test_an_old_token_under_another_name_ends_the_session(world: World) -> None:
    who = await world.person()
    http, tokens = await phone(world, who)
    new = (await again(http, tokens["refresh"], str(uuid7()))).json()
    async with world.browser() as thief:
        assert (await again(thief, tokens["refresh"], str(uuid7()))).status_code == 401
    assert (await again(http, new["refresh"], str(uuid7()))).status_code == 401
    assert (await http.get("/v1/me")).status_code == 401
    assert (await letters(world, who.email))[-1].kind == "refresh_reused"


async def test_tokens_of_a_browser_and_of_a_phone_do_not_mix(world: World) -> None:
    who = await world.person()
    http, tokens = await phone(world, who)
    cookie = who.http.cookies.get("refresh", path="/v1/auth/refresh") or ""
    assert (await again(http, cookie, str(uuid7()))).status_code == 401
    async with world.browser() as page:
        page.cookies.set("refresh", tokens["refresh"], domain="core.test", path="/v1/auth/refresh")
        assert (await page.post("/v1/auth/refresh")).status_code == 401
    # Neither attempt harmed the real ones
    assert (await who.http.get("/v1/me")).status_code == 200
    assert (await again(http, tokens["refresh"], str(uuid7()))).status_code == 200


async def test_a_wrong_header_does_not_fall_back_to_the_cookie(world: World) -> None:
    who = await world.person()
    r = await who.http.get("/v1/me", headers={"authorization": "Bearer nonsense"})
    assert r.status_code == 401


async def test_a_browser_session_begun_only_for_the_app_ends_with_it(world: World) -> None:
    who = await world.person()
    body = {"challenge": challenge(), "only_for_app": True}
    r = await who.http.post("/v1/auth/phone-codes", json=body)
    assert (await who.http.get("/v1/me")).status_code == 200
    opened = await exchange(world, r.json()["code"])
    assert opened.status_code == 201, opened.text
    async with world.browser() as app:
        app.headers["authorization"] = f"Bearer {opened.json()['access']}"
        assert (await app.get("/v1/me")).status_code == 200
        [left] = (await app.get("/v1/me/sessions")).json()
    assert left["device"] == "Stratum app on iPhone"


async def test_one_person_has_only_so_many_phones(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(phones, "MOST_PHONES", 2)
    who = await world.person()
    first, second, third = [(await phone(world, who))[1] for _ in range(3)]
    async with world.browser() as http:
        codes = [(await again(http, t["refresh"], str(uuid7()))).status_code
                 for t in (first, second, third)]  # fmt: skip
    assert codes == [401, 200, 200]
