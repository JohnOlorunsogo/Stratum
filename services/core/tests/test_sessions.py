import asyncio
from datetime import timedelta
from uuid import UUID

import httpx
import pytest

from core.identity import sessions
from core.kit.config import settings
from core.kit.db import Module
from core.kit.keys import ACCESS_LENGTH, Keys, keys
from tests.world import Person, World, audited, letters


async def age(world: World, session_id: UUID, **columns: str) -> None:
    """Make a session look older."""
    async with world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        for column, by in columns.items():
            await tx.run(
                f"UPDATE identity.session SET {column} = {column} - CAST(:by AS interval)"
                " WHERE id = :id",
                by=by, id=session_id,
            )  # fmt: skip


async def refresh(who: Person, token: str | None = None) -> httpx.Response:
    if token:
        who.http.cookies.set("refresh", token, domain="core.test", path="/v1/auth/refresh")
    return await who.http.post("/v1/auth/refresh")


def refresh_token(who: Person) -> str:
    return who.http.cookies.get("refresh", path="/v1/auth/refresh") or ""


async def test_refreshing_replaces_both_tokens(world: World) -> None:
    who = await world.person()
    before = refresh_token(who)
    r = await refresh(who)
    assert r.status_code == 204
    assert refresh_token(who) != before
    cookies = r.headers.get_list("set-cookie")
    assert all("HttpOnly" in c for c in cookies)
    assert any("Path=/v1/auth/refresh" in c and "SameSite=strict" in c for c in cookies)
    assert (await who.http.get("/v1/me")).status_code == 200


async def test_reusing_an_old_refresh_token_ends_the_whole_family(world: World) -> None:
    """Gate. The thief and the owner both hold tokens of one session, and both lose it."""
    who = await world.join(world.a)
    stolen = refresh_token(who)
    assert (await refresh(who)).status_code == 204
    good = refresh_token(who)
    await age(world, who.session_id, refreshed_at="11 seconds")

    thief = Person(who.id, who.email, world.browser())
    assert (await refresh(thief, stolen)).status_code == 401
    assert (await refresh(who, good)).status_code == 401
    assert (await who.http.get("/v1/me")).status_code == 401
    assert (await letters(world, who.email))[-1].kind == "refresh_reused"
    ended = [e for a, e in await audited(world, world.a) if a == "session.ended"]
    assert ended[-1]["data"]["detail"] == {"reason": "reused"}


async def test_a_much_older_token_ends_it_even_at_the_same_moment(world: World) -> None:
    who = await world.person()
    old = refresh_token(who)
    for _ in range(2):
        assert (await refresh(who)).status_code == 204
    assert (await refresh(who, old)).status_code == 401
    assert (await who.http.get("/v1/me")).status_code == 401


async def test_twenty_tabs_refreshing_together_stay_signed_in(world: World) -> None:
    who = await world.person()
    token = refresh_token(who)
    tabs = [Person(who.id, who.email, world.browser()) for _ in range(20)]
    replies = await asyncio.gather(*(refresh(t, token) for t in tabs))
    assert [r.status_code for r in replies] == [204] * 20
    assert len({refresh_token(t) for t in tabs}) == 1
    assert (await refresh(tabs[7])).status_code == 204


async def test_other_sessions_survive(world: World) -> None:
    phone = await world.person()
    laptop = await world.signed_in(phone.id, phone.email)
    assert (await phone.http.delete(f"/v1/me/sessions/{phone.session_id}")).status_code == 204
    assert (await phone.http.get("/v1/me")).status_code == 401
    assert (await laptop.http.get("/v1/me")).status_code == 200


async def test_ending_a_session_from_another_device(world: World) -> None:
    """Gate, the half that concerns the API."""
    phone = await world.join(world.a)
    laptop = await world.signed_in(phone.id, phone.email)
    listed = (await laptop.http.get("/v1/me/sessions")).json()
    assert [s["current"] for s in listed] == [True, False]
    assert (await laptop.http.delete(f"/v1/me/sessions/{phone.session_id}")).status_code == 204
    assert (await phone.http.get(world.a.path)).status_code == 401
    assert (await refresh(phone)).status_code == 401
    assert len((await laptop.http.get("/v1/me/sessions")).json()) == 1


async def test_ending_someone_elses_session_is_not_possible(world: World) -> None:
    a, b = await world.person(), await world.person()
    assert (await a.http.delete(f"/v1/me/sessions/{b.session_id}")).status_code == 404
    assert (await b.http.get("/v1/me")).status_code == 200


async def test_ending_all_others(world: World) -> None:
    here = await world.person()
    others = [await world.signed_in(here.id, here.email) for _ in range(2)]
    assert (await here.http.post("/v1/me/sessions/end-others")).status_code == 204
    assert (await here.http.get("/v1/me")).status_code == 200
    for o in others:
        assert (await o.http.get("/v1/me")).status_code == 401


@pytest.mark.parametrize(
    ("column", "by"), [("refreshed_at", "7 days 1 second"), ("expires_at", "30 days 1 second")]
)
async def test_unused_and_old_sessions_run_out(world: World, column: str, by: str) -> None:
    who = await world.person()
    await age(world, who.session_id, **{column: by})
    assert (await who.http.get("/v1/me")).status_code == 401
    assert (await refresh(who)).status_code == 401


async def test_an_access_token_runs_out_and_cannot_be_altered(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    who = await world.person()
    good = who.http.cookies["access"]
    assert keys().read_access_token(good) == (who.id, who.session_id)
    assert keys().read_access_token(good[:-4] + "AAAA") is None
    assert Keys(["another secret"]).read_access_token(good) is None
    assert Keys(["new secret", *settings().secret_keys]).read_access_token(good)
    monkeypatch.setattr("core.kit.keys.ACCESS_LENGTH", -timedelta(seconds=1))
    assert keys().read_access_token(keys().access_token(who.id, who.session_id)) is None
    assert timedelta(minutes=10) == ACCESS_LENGTH


async def test_a_new_browser_is_reported_once(world: World) -> None:
    """The first ever sign-in is not news. A second browser is, and the first again is not."""
    user_id, email = await world.account()

    async def sign_in(device: str | None) -> str | None:
        async with world.run.db.transaction(Module.IDENTITY, org_id=None, user_id=user_id) as tx:
            return (
                await sessions.start(tx, user_id, ["passkey"], strong=True, device=device)
            ).device

    first = await sign_in(None)
    assert await letters(world, email) == []
    assert await sign_in(first) is None
    assert await letters(world, email) == []
    await sign_in(None)
    assert [m.kind for m in await letters(world, email)] == ["new_device"]


async def test_requests_are_limited_for_each_person(world: World) -> None:
    who, other = await world.person(), await world.person()
    r = await who.http.get("/v1/me")
    assert (r.headers["ratelimit-limit"], r.headers["ratelimit-remaining"]) == ("600", "599")
    from core.kit.limits import PERSON

    for _ in range(PERSON.limit):
        await world.run.limits._use(PERSON, str(who.id), 1)
    r = await who.http.get("/v1/me")
    assert (r.status_code, r.json()["code"]) == (429, "too_many_requests")
    assert int(r.headers["retry-after"]) <= 60
    assert (await other.http.get("/v1/me")).status_code == 200
