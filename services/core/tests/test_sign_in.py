"""Signing up, signing in and getting back in, through the API as a browser would."""

import time
from typing import Any
from uuid import uuid7

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from core.identity import auth_api, passwords, resealing
from core.kit.config import settings
from core.kit.db import Module
from core.kit.keys import Keys
from core.kit.limits import Rule
from tests.authenticator import Authenticator
from tests.world import PASSWORD, SECRET, World, app_code, audited, later_code, letters, newest

STRONG = "marble otter whistles under nine lamps"


async def start(world: World, email: str) -> tuple[httpx.AsyncClient, str]:
    http = world.browser()
    r = await http.post("/v1/auth/sign-up", json={"email": email})
    assert (r.status_code, r.text) == (202, "null")
    return http, (await newest(world, email, "sign_up")).token


async def passkey_for(http: httpx.AsyncClient, token: str, **options: Any) -> httpx.Response:
    offer = await http.post("/v1/auth/enrol/passkey/options", json={"token": token, "name": "Kim"})
    assert offer.status_code == 200, offer.text
    device = options.pop("device", None) or Authenticator(**options)
    return await http.post(
        "/v1/auth/enrol/passkey",
        json={
            "token": token,
            "name": "Kim",
            "flow": offer.json()["flow"],
            "credential": device.create(offer.json()["options"]),
        },
    )


async def use_passkey(http: httpx.AsyncClient, device: Authenticator, **more: Any) -> int:
    offer = (await http.post("/v1/auth/passkey/options")).json()
    r = await http.post(
        "/v1/auth/passkey",
        json={"flow": offer["flow"], "credential": device.use(offer["options"])} | more,
    )
    return r.status_code


def fresh() -> str:
    return f"kim-{uuid7()}@example.test"


# --- sign-up ----------------------------------------------------------------


async def test_sign_up_with_a_passkey(world: World) -> None:
    email, device = fresh(), Authenticator()
    http, token = await start(world, email.upper())
    r = await http.post("/v1/auth/enrol", json={"token": token})
    assert (r.json()["purpose"], r.json()["email"]) == ("sign_up", email)
    r = await passkey_for(http, token, device=device)
    assert r.status_code == 200, r.text
    assert len(set(r.json()["recovery_codes"])) == 10
    me = (await http.get("/v1/me")).json()
    assert (me["user"]["name"], me["organizations"], me["strong"]) == ("Kim", [], True)

    again = await passkey_for_error(http, token)
    assert again == "expired", "the link works once"
    elsewhere = world.browser()
    assert await use_passkey(elsewhere, device) == 204
    assert (await elsewhere.get("/v1/me")).json()["user"]["email"] == email


async def passkey_for_error(http: httpx.AsyncClient, token: str) -> str:
    r = await http.post("/v1/auth/enrol/passkey/options", json={"token": token, "name": "Kim"})
    return str(r.json()["code"])


async def test_sign_up_with_a_password_needs_an_app(world: World) -> None:
    email = fresh()
    http, token = await start(world, email)
    body = {"token": token, "name": "Kim", "password": STRONG}
    r = await http.post("/v1/auth/enrol/password", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["picture"].startswith("data:image/svg+xml")
    assert (await http.get("/v1/me")).status_code == 401, "no account yet"
    r = await http.post("/v1/auth/enrol/code", json={"token": token, "code": "000000"})
    assert (r.status_code, r.json()["code"]) == (401, "wrong_code")


async def test_a_password_sign_up_finishes_with_the_right_code(world: World) -> None:
    import base64

    from core.identity import totp

    email = fresh()
    http, token = await start(world, email)
    body = {"token": token, "name": "Kim", "password": STRONG}
    setup = (await http.post("/v1/auth/enrol/password", json=body)).json()
    code = totp.code(base64.b32decode(setup["secret"]), totp.now())
    r = await http.post("/v1/auth/enrol/code", json={"token": token, "code": code})
    assert len(r.json()["recovery_codes"]) == 10
    kinds = [m["kind"] for m in (await http.get("/v1/me/methods")).json()["items"]]
    assert sorted(kinds) == ["password", "totp"]

    other = world.browser()
    flow = (
        await other.post("/v1/auth/password", json={"email": email, "password": STRONG})
    ).json()["flow"]
    r = await other.post("/v1/auth/second-factor", json={"flow": flow, "code": code})
    assert r.json()["code"] == "wrong_code", "the code that finished sign-up works once"


async def test_signing_up_twice_says_so_only_by_email(world: World) -> None:
    _, email = await world.account()
    http = world.browser()
    known = await http.post("/v1/auth/sign-up", json={"email": email})
    new = await http.post("/v1/auth/sign-up", json={"email": fresh()})
    assert (known.status_code, known.text) == (new.status_code, new.text)
    assert [m.kind for m in await letters(world, email)] == ["already_registered"]


async def test_two_links_for_one_address_make_one_account(world: World) -> None:
    email = fresh()
    http, first = await start(world, email)
    _, second = await start(world, email)
    assert (await passkey_for(http, first)).status_code == 200
    r = await passkey_for(world.browser(), second)
    assert (r.status_code, r.json()["code"]) == (409, "already_registered")


@pytest.mark.parametrize("email", ["kim", "kim@", "kim@localhost", "a b@example.test", "@x.test",
                                   "kim@example.test\nBcc: all@example.test",
                                   # Mail software reads this as another address, then a second one
                                   "=?utf-8?q?evil=40evil.test=2c?=x@example.test",
                                   "kim%evil.test@example.test", "ü@example.test",
                                   "k..m@example.test",
                                   f"{'k' * 65}@example.test"])  # fmt: skip
async def test_unusable_addresses(world: World, email: str) -> None:
    r = await world.browser().post("/v1/auth/sign-up", json={"email": email})
    assert r.status_code == 422


@pytest.mark.parametrize(
    "options", [{"origin": "https://evil.example"}, {"site": "evil.example"},
                {"checks_person": False}],
)  # fmt: skip
async def test_passkeys_from_elsewhere_are_refused(world: World, options: dict[str, Any]) -> None:
    http, token = await start(world, fresh())
    r = await passkey_for(http, token, **options)
    assert (r.status_code, r.json()["code"]) == (401, "passkey_refused")
    assert (await passkey_for(http, token)).status_code == 200, "and the link still works"


async def test_a_copied_passkey_that_counts_is_refused(world: World) -> None:
    device = Authenticator(count=5)
    http, token = await start(world, fresh())
    assert (await passkey_for(http, token, device=device)).status_code == 200
    assert await use_passkey(world.browser(), device) == 401
    device.count = 6
    assert await use_passkey(world.browser(), device) == 204


async def test_a_refused_passkey_is_on_the_audit_log(world: World) -> None:
    who, device = await world.join(world.a), Authenticator(count=5)
    offer = (await who.http.post("/v1/me/passkeys/options")).json()
    body = {"flow": offer["flow"], "credential": device.create(offer["options"])}
    assert (await who.http.post("/v1/me/passkeys", json=body)).status_code == 201
    assert await use_passkey(world.browser(), device) == 401
    action, event = (await audited(world, world.a))[-1]
    assert (action, event["data"]["detail"]) == ("session.failed", {"method": "passkey"})


@pytest.mark.parametrize("name", ["Confirm at https://evil.test", "See www.evil.test now",
                                  "evil.test/login", "Kim\u202egpj", "Kim\x1b[2J"])  # fmt: skip
async def test_names_that_could_mislead_are_refused(world: World, name: str) -> None:
    who = await world.person()
    for method, path in (("PATCH", "/v1/me"), ("POST", "/v1/orgs")):
        r = await who.http.request(method, path, json={"name": name})
        assert (r.status_code, r.json()["code"]) == (422, "name_not_allowed"), path


async def test_ordinary_names_are_fine(world: World) -> None:
    who = await world.person()
    for typed, kept in (
        ("  Ann\n Lee ", "Ann Lee"), ("Booking.com", "Booking.com"), ("José d'Arc-Ōe", None),
        ("می\u200cخواهم", None),  # noqa: RUF001
    ):  # fmt: skip
        assert (await who.http.patch("/v1/me", json={"name": typed})).status_code in (200, 204)
        assert (await who.http.get("/v1/me")).json()["user"]["name"] == (kept or typed)


async def test_a_passkey_answer_works_once(world: World) -> None:
    device = Authenticator()
    http, token = await start(world, fresh())
    await passkey_for(http, token, device=device)
    offer = (await http.post("/v1/auth/passkey/options")).json()
    body = {"flow": offer["flow"], "credential": device.use(offer["options"])}
    assert (await world.browser().post("/v1/auth/passkey", json=body)).status_code == 204
    assert (await world.browser().post("/v1/auth/passkey", json=body)).status_code == 410


# --- passwords --------------------------------------------------------------


async def first_step(http: httpx.AsyncClient, email: str, password: str = PASSWORD) -> Any:
    return await http.post("/v1/auth/password", json={"email": email, "password": password})


async def test_a_password_alone_is_never_enough(world: World) -> None:
    _, email = await world.account()
    http = world.browser()
    r = await first_step(http, email)
    assert r.status_code == 200
    assert (await http.get("/v1/me")).status_code == 401
    r = await http.post(
        "/v1/auth/second-factor", json={"flow": r.json()["flow"], "code": app_code()}
    )
    assert r.status_code == 204, r.text
    me = (await http.get("/v1/me")).json()
    assert (me["user"]["email"], me["strong"], me["recent"]) == (email, True, True)


async def test_wrong_passwords_and_unknown_accounts_look_the_same(world: World) -> None:
    who = await world.join(world.a)
    http = world.browser()
    wrong = await first_step(http, who.email, "not the password at all")
    nobody = await first_step(http, fresh())
    assert wrong.status_code == nobody.status_code == 401
    strip = lambda r: {k: v for k, v in r.json().items() if k != "trace_id"}  # noqa: E731
    assert strip(wrong) == strip(nobody)
    failed = [e for a, e in await audited(world, world.a) if a == "session.failed"][-1]
    assert (failed["subject"], failed["actorid"]) == (str(who.id), None)


async def test_codes_run_out_of_tries(world: World) -> None:
    _, email = await world.account()
    http = world.browser()
    flow = (await first_step(http, email)).json()["flow"]
    codes = []
    for _ in range(5):
        r = await http.post("/v1/auth/second-factor", json={"flow": flow, "code": "000000"})
        codes.append(r.json()["code"])
    assert codes == ["wrong_code"] * 5
    r = await http.post("/v1/auth/second-factor", json={"flow": flow, "code": app_code()})
    assert r.json()["code"] == "expired"


async def test_guessing_passwords_is_limited_but_does_not_lock_the_owner_out(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Few tries in a long window, so a run rarely crosses into the next window
    monkeypatch.setattr(auth_api, "ACCOUNT_HERE", Rule("test-account-here", 3, 24 * 3600))
    _, email = await world.account()
    guesser = world.browser()
    seen = [(await first_step(guesser, email, "wrong password")).status_code for _ in range(4)]
    assert seen == [401, 401, 401, 429]
    assert (await first_step(world.browser(), email)).status_code == 200


async def test_a_known_browser_is_not_locked_out_by_strangers(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, email = await world.account()
    mine = world.browser()
    flow = (await first_step(mine, email)).json()["flow"]
    r = await mine.post("/v1/auth/second-factor", json={"flow": flow, "code": app_code()})
    assert r.status_code == 204
    monkeypatch.setattr(auth_api, "ACCOUNT", Rule("test-account", 2, 24 * 3600))
    codes = [(await first_step(world.browser(), email, "wrong")).status_code for _ in range(3)]
    assert codes == [401, 401, 429]
    assert (await first_step(world.browser(), email)).status_code == 429
    assert (await first_step(mine, email)).status_code == 200


async def test_wrong_codes_are_reported_once(world: World) -> None:
    _, email = await world.account()
    http = world.browser()
    for _ in range(2):
        flow = (await first_step(http, email)).json()["flow"]
        for _ in range(4):
            await http.post("/v1/auth/second-factor", json={"flow": flow, "code": "000000"})
    assert [m.kind for m in await letters(world, email)] == ["wrong_codes"]


async def test_replies_take_the_same_time(world: World) -> None:
    """Whether there is an account must not show in how long the answer takes."""
    who = await world.person()
    for path in ("sign-up", "recover"):
        for email in (who.email, fresh()):
            began = time.monotonic()
            await world.browser().post(f"/v1/auth/{path}", json={"email": email})
            assert time.monotonic() - began >= auth_api.LEAST


async def test_recovery_codes_work_once_however_they_are_typed(world: World) -> None:
    who = await world.person()
    codes = (await who.http.post("/v1/me/recovery-codes")).json()["recovery_codes"]
    for typed, expected in ((codes[0].upper().replace("-", " "), 204), (codes[0], 401)):
        http = world.browser()
        flow = (await first_step(http, who.email)).json()["flow"]
        r = await http.post("/v1/auth/second-factor", json={"flow": flow, "code": typed})
        assert r.status_code == expected
    assert (await who.http.get("/v1/me/methods")).json()["recovery_codes_left"] == 9


@pytest.mark.parametrize(
    ("password", "code"),
    [
        ("short", "password_short"),
        ("passwordpassword1", "password_common"),
        ("Password123456789!", "password_common"),
        ("aaaaaaaaaaaaaaaaaaaa", "password_common"),
        ("abcdefghijklmnopqrstuvwxyz", "password_common"),
        ("correct horse battery staple", "password_common"),
        ("kimberley kimberley 2027", "password_common"),
        ("xk4xk4xk4xk4xk4xk4", "password_common"),
        (PASSWORD, None),
        ("Tr7#mQz!9pLw@2vXe", None),
        ("vier Tassen Kaffee am Morgen", None),
    ],
)
def test_easy_passwords(password: str, code: str | None) -> None:
    from core.kit.errors import Problem

    try:
        passwords.check(password, email="kimberley@example.test", name="Kimberley Stone")
        found = None
    except Problem as e:
        found = e.code
    assert found == code


# --- lost access ------------------------------------------------------------


async def test_recovering_needs_the_mailbox_and_a_code(world: World) -> None:
    who = await world.join(world.a)
    http = world.browser()
    r = await http.post("/v1/auth/recover", json={"email": who.email})
    assert r.status_code == 202
    token = (await newest(world, who.email, "recover")).token
    # The link alone opens nothing, not even with the enrolment endpoints
    assert (await http.post("/v1/auth/enrol", json={"token": token})).status_code == 410
    r = await http.post("/v1/auth/recover/prove", json={"token": token, "code": "123456"})
    assert r.json()["code"] == "wrong_code"
    r = await http.post("/v1/auth/recover/prove", json={"token": token, "code": app_code()})
    assert r.status_code == 200, r.text
    device = Authenticator()
    r = await passkey_for(http, r.json()["flow"], device=device)
    assert r.status_code == 200, r.text
    assert (await who.http.get("/v1/me")).status_code == 401, "old sessions end"
    assert (await http.get("/v1/me")).json()["organizations"][0]["need"] is None
    assert [m.kind for m in await letters(world, who.email)][-2:] == [
        "methods_changed",
        "new_device",
    ]
    # The password was not reset, so it still works beside the new passkey
    assert await use_passkey(world.browser(), device) == 204
    assert (await first_step(world.browser(), who.email)).status_code == 200


async def test_recovering_an_unknown_address_looks_the_same(world: World) -> None:
    email = fresh()
    r = await world.browser().post("/v1/auth/recover", json={"email": email})
    assert (r.status_code, r.text) == (202, "null")
    assert await letters(world, email) == []


# --- changing how you sign in -----------------------------------------------


async def later(world: World, session_id: object, by: str = "11 minutes") -> None:
    async with world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        await tx.run(
            "UPDATE identity.session SET confirmed_at = confirmed_at - CAST(:by AS interval)"
            " WHERE id = :id",
            by=by, id=session_id,
        )  # fmt: skip


async def test_sensitive_changes_need_a_recent_sign_in(world: World) -> None:
    who = await world.person()
    await later(world, who.session_id)
    calls = [
        ("POST", "/v1/me/passkeys/options", None),
        ("PUT", "/v1/me/password", {"password": STRONG}),
        ("POST", "/v1/me/app", None),
        ("POST", "/v1/me/recovery-codes", None),
        ("DELETE", f"/v1/me/methods/{uuid7()}", None),
    ]
    for method, path, body in calls:
        r = await who.http.request(method, path, json=body)
        assert (r.status_code, r.json()["code"]) == (403, "confirm_sign_in"), path
    before = who.session_id
    flow = (await first_step(who.http, who.email)).json()["flow"]
    r = await who.http.post(
        "/v1/auth/second-factor", json={"flow": flow, "code": app_code(), "confirm": True}
    )
    assert r.status_code == 204
    assert who.session_id == before, "the same session goes on"
    assert (await who.http.post("/v1/me/recovery-codes")).status_code == 200


async def test_one_factor_cannot_make_itself_two(world: World) -> None:
    """Whoever holds someone's Google account must not be able to add a passkey of their own."""
    user_id, email = await world.account()
    weak = await world.signed_in(user_id, email, methods=("google",))
    calls = [
        ("POST", "/v1/me/passkeys/options", None),
        ("PUT", "/v1/me/password", {"password": STRONG}),
        ("POST", "/v1/me/app", None),
        ("POST", "/v1/me/recovery-codes", None),
        ("DELETE", f"/v1/me/methods/{uuid7()}", None),
    ]
    for method, path, body in calls:
        r = await weak.http.request(method, path, json=body)
        assert (r.status_code, r.json()["code"]) == (403, "second_factor_first"), path
    r = await weak.http.post("/v1/me/second-factor", json={"code": app_code()})
    assert r.status_code == 204
    assert (await weak.http.post("/v1/me/recovery-codes")).status_code == 200


async def test_a_second_factor_counts_only_beside_a_recent_first(world: World) -> None:
    user_id, email = await world.account()
    weak = await world.signed_in(user_id, email, methods=("google",))
    await later(world, weak.session_id)
    r = await weak.http.post("/v1/me/second-factor", json={"code": app_code()})
    assert (r.status_code, r.json()["code"]) == (403, "confirm_sign_in")
    await later(world, weak.session_id, "-2 minutes")  # Now 9 minutes ago
    r = await weak.http.post("/v1/me/second-factor", json={"code": app_code()})
    assert r.status_code == 204
    await later(world, weak.session_id, "2 minutes")
    assert (await weak.http.get("/v1/me")).json()["recent"] is False, "it was not a new sign-in"


async def test_steps_begun_before_a_change_do_not_finish_after_it(world: World) -> None:
    who = await world.person()
    thief = world.browser()
    flow = (await first_step(thief, who.email)).json()["flow"]
    assert (await who.http.put("/v1/me/password", json={"password": STRONG})).status_code == 204
    r = await thief.post("/v1/auth/second-factor", json={"flow": flow, "code": app_code()})
    assert (r.status_code, r.json()["code"]) == (410, "expired")


async def test_confirming_as_someone_else_is_refused(world: World) -> None:
    who = await world.person()
    _, other = await world.account()
    flow = (await first_step(who.http, other)).json()["flow"]
    r = await who.http.post(
        "/v1/auth/second-factor", json={"flow": flow, "code": app_code(), "confirm": True}
    )
    assert (r.status_code, r.json()["code"]) == (403, "other_person")


async def test_adding_and_removing_methods(world: World) -> None:
    who = await world.join(world.a)
    offer = (await who.http.post("/v1/me/passkeys/options")).json()
    device = Authenticator()
    r = await who.http.post(
        "/v1/me/passkeys",
        json={
            "flow": offer["flow"],
            "credential": device.create(offer["options"]),
            "name": "Work laptop",
        },
    )
    assert r.status_code == 201, r.text
    assert len(r.json()["recovery_codes"]) == 10, "the first ones"
    methods = {m["kind"]: m for m in (await who.http.get("/v1/me/methods")).json()["items"]}
    assert methods["passkey"]["name"] == "Work laptop"

    async def remove(kind: str) -> tuple[int, str]:
        r = await who.http.delete(f"/v1/me/methods/{methods[kind]['id']}")
        return r.status_code, "" if r.status_code == 200 else r.json()["code"]

    assert await remove("totp") == (409, "password_needs_code")
    assert (await remove("password"))[0] == 200
    assert (await remove("totp"))[0] == 200
    assert await remove("passkey") == (409, "last_method")
    assert (await first_step(world.browser(), who.email)).status_code == 401
    actions = [a for a, e in await audited(world, world.a) if e["subject"] == str(who.id)]
    assert actions == ["member.added", "method.added", "method.removed", "method.removed",
                       "session.failed"]  # fmt: skip


async def test_someone_elses_method_cannot_be_removed(world: World) -> None:
    a, b = await world.person(), await world.person()
    theirs = (await b.http.get("/v1/me/methods")).json()["items"][0]["id"]
    assert (await a.http.delete(f"/v1/me/methods/{theirs}")).status_code == 404


async def test_a_new_password_ends_other_sessions(world: World) -> None:
    here = await world.person()
    other = await world.signed_in(here.id, here.email)
    assert (await here.http.put("/v1/me/password", json={"password": STRONG})).status_code == 204
    assert (await here.http.get("/v1/me")).status_code == 200
    assert (await other.http.get("/v1/me")).status_code == 401
    assert (await first_step(world.browser(), here.email)).status_code == 401
    assert (await first_step(world.browser(), here.email, STRONG)).status_code == 200


async def test_secrets_are_stored_sealed(world: World) -> None:
    user_id, _ = await world.account()
    async with world.run.db.transaction(Module.IDENTITY, org_id=None) as tx:
        sealed = await tx.value(
            "SELECT sealed_secret FROM identity.credential WHERE user_id = :u AND kind = 'totp'",
            u=user_id,
        )
    assert SECRET not in bytes(sealed)
    assert later_code() != ""


async def test_an_old_secret_key_can_go(
    world: World, relay_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, _ = await world.account()
    org, db, old = await world.org("Keys"), world.run.db, settings().secret_keys
    async with db.transaction(Module.IDENTITY, org_id=org.id) as tx:
        await tx.run(
            "INSERT INTO identity.sso (org_id, kind, issuer, client_id, sealed_secret)"
            " VALUES (:org, 'oidc', 'https://sso.nowhere.test', 'keys', :sealed)"
            " ON CONFLICT DO NOTHING",
            org=org.id, sealed=Keys(old).seal("sso", b"hidden", org.id),
        )  # fmt: skip

    async def closed_by(ring: Keys) -> int:
        monkeypatch.setattr(resealing, "keys", lambda: ring)
        return await resealing.reseal(relay_engine, db)

    try:
        assert await closed_by(Keys(["new", *old])) >= 2
        async with db.transaction(Module.IDENTITY, org_id=None) as tx:
            app = await tx.value(
                "SELECT sealed_secret FROM identity.credential WHERE user_id = :u"
                " AND kind = 'totp'",
                u=user_id,
            )
        async with db.transaction(Module.IDENTITY, org_id=org.id) as tx:
            sso = await tx.value(
                "SELECT sealed_secret FROM identity.sso WHERE org_id = :org", org=org.id
            )
        # Without the old one
        alone = Keys(["new"])
        assert alone.unseal("totp", bytes(app), user_id) == SECRET
        assert alone.unseal("sso", bytes(sso), org.id) == b"hidden"
        assert await closed_by(alone) == 0
    finally:
        await closed_by(Keys([*old, "new"]))


async def test_signing_in_replaces_the_session_that_was_there(world: World) -> None:
    who = await world.person()
    old = who.http.cookies["access"]
    flow = (await first_step(who.http, who.email)).json()["flow"]
    await who.http.post("/v1/auth/second-factor", json={"flow": flow, "code": app_code()})
    assert who.http.cookies["access"] != old
    assert len((await who.http.get("/v1/me/sessions")).json()) == 1
