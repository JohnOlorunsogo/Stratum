"""Signing up, signing in and getting back in. None of these needs a session."""

import asyncio
import re
import time
import unicodedata
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Annotated, Any, Literal
from uuid import UUID, uuid7

from fastapi import APIRouter, Response
from fastapi.responses import RedirectResponse
from pydantic import AfterValidator, BaseModel, Field

from core.identity import (
    accounts,
    flows,
    joining,
    mails,
    organizations,
    passkeys,
    passwords,
    providers,
    sessions,
    totp,
)
from core.identity.accounts import New
from core.identity.browser import Browser, Here
from core.identity.flows import Flow
from core.identity.providers import NAMES, Profile, ProviderName
from core.identity.public import Session, ensure_recent, ensure_strong
from core.identity.sessions import Method, SignedIn
from core.kit.api import Body
from core.kit.caller import current_caller, device_name
from core.kit.config import settings
from core.kit.db import Module, Tx
from core.kit.errors import Problem
from core.kit.keys import keys
from core.kit.limits import Rule
from core.kit.runtime import Run, Runtime

router = APIRouter(prefix="/v1/auth", tags=["sign-in"])

NETWORK = Rule("sign-in-network", 100, 900)
ACCOUNT_HERE = Rule("sign-in-account-network", 20, 900)
ACCOUNT = Rule("sign-in-account", 200, 3600)
# A browser that signed this person in before counts apart. Strangers cannot use up its tries.
DEVICE = Rule("sign-in-device", 20, 900)
CODES = Rule("codes", 20, 900)
# Codes are short: without this, a year of patient guessing would find one
CODES_DAY = Rule("codes-day", 60, 24 * 3600)
WRONG_CODES = Rule("codes-wrong", 5, 24 * 3600)
MAIL_TO = Rule("mail-to", 5, 3600)
MAIL_FROM = Rule("mail-from-network", 60, 3600)

# Fewer characters than the standard allows. Mail software reads some of the others, such as
# "=?", as instructions, and then delivers to an address other than the one we see here.
_ATOM = r"[a-z0-9#$&'*+/^_{|}~-]+"
_EMAIL = re.compile(rf"(?=[^@]{{1,64}}@){_ATOM}(\.{_ATOM})*@([a-z0-9-]+\.)+[a-z][a-z0-9-]+")
_WEB = re.compile(r"://|\bwww\.|\w\.\w+/")


def _email(value: str) -> str:
    value = value.lower()
    if len(value) > 254 or not _EMAIL.fullmatch(value):
        raise ValueError("Write an email address such as name@example.com")
    return value


def _name(value: str) -> str:
    """Names go into emails that we send, so they may not look like part of the message."""
    value = " ".join(value.split())
    hidden = any(unicodedata.category(c)[0] == "C" and c not in "\u200c\u200d" for c in value)
    if not value or hidden or _WEB.search(value.lower()):
        raise Problem(
            422, "name_not_allowed", "A name cannot hold a web address or hidden characters"
        )
    return value


Email = Annotated[str, AfterValidator(_email)]
Name = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_name)]
Token = Annotated[str, Field(max_length=200)]
Password = Annotated[str, Field(max_length=256)]
Code = Annotated[str, Field(min_length=6, max_length=40)]
Credential = dict[str, Any]


def nobody(run: Runtime) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.IDENTITY, org_id=None)


# Known and unknown addresses take different work. Replies wait until this many seconds have
# passed, so nobody can tell the two apart by timing.
LEAST = 0.4


@asynccontextmanager
async def _same_time() -> AsyncIterator[None]:
    start = time.monotonic()
    try:
        yield
    finally:
        await asyncio.sleep(max(0.0, LEAST - (time.monotonic() - start)))


async def _slow_down(run: Runtime, email: str | None = None, device: str | None = None) -> None:
    network = current_caller.get().network
    await run.limits.hit(NETWORK, network)
    if not email:
        return
    async with nobody(run) as tx:
        known = await accounts.knows_device(tx, email, device)
    if known:
        await run.limits.hit(DEVICE, f"{email} {device}")
    else:
        await run.limits.hit(ACCOUNT_HERE, f"{email} {network}")
        await run.limits.hit(ACCOUNT, email)


async def _slow_mail(run: Runtime, email: str, why: Literal["sign-up", "recover"]) -> None:
    await run.limits.hit(MAIL_FROM, current_caller.get().network)
    await slow_mail_to(run, email, why)


async def slow_mail_to(
    run: Runtime, email: str, why: Literal["sign-up", "recover", "invite", "reset"]
) -> None:
    # Apart, so nobody can block someone's recovery by signing them up over and over
    await run.limits.hit(MAIL_TO, f"{why} {email}")


async def count_code(run: Runtime, who: str) -> None:
    await run.limits.hit(CODES, who)
    await run.limits.hit(CODES_DAY, who)


async def tell_of_wrong_codes(run: Runtime, tx: Tx, user_id: UUID) -> None:
    """Whoever types codes already got past the first step, so the person should know."""
    if await run.limits.count(WRONG_CODES, str(user_id)) == WRONG_CODES.limit:
        await mails.queue(
            tx, "wrong_codes", await accounts.email_of(tx, user_id),
            device=device_name(current_caller.get().agent), at=sessions.clock(),
        )  # fmt: skip


# --- sign-up ----------------------------------------------------------------


class EmailOnly(Body):
    email: Email


@router.post("/sign-up", status_code=202, operation_id="signUp")
async def sign_up(body: EmailOnly, run: Run) -> None:
    """Always the same answer. The email says whether there is already an account."""
    await _slow_mail(run, body.email, "sign-up")
    async with _same_time(), nobody(run) as tx:
        await _mail_sign_up(tx, body.email)


async def _mail_sign_up(tx: Tx, email: str, **more: Any) -> None:
    if await accounts.id_for_email(tx, email):
        await mails.queue(tx, "already_registered", email)
        return
    flow = await flows.begin(
        tx, "enrol", lasts=flows.LONG, purpose="sign_up", email=email, account=str(uuid7()), **more
    )
    await mails.queue(tx, "sign_up", email, flow=str(flow.id))


# --- setting up a first or replacement way to sign in -----------------------
# Reached from an emailed link, so the email is proven. Nothing is stored on the account until
# the new method has been shown to work.


class EnrolToken(Body):
    token: Token


class Enrolment(BaseModel):
    purpose: Literal["sign_up", "reset", "recover"]
    email: str
    name: str
    organization: str | None
    provider: ProviderName | None


class PasskeyOffer(BaseModel):
    flow: str
    options: dict[str, Any]


class EnrolPasskey(EnrolToken):
    name: Name
    flow: Token
    credential: Credential


class EnrolPassword(EnrolToken):
    name: Name
    password: Password


class AppSetup(BaseModel):
    """Shown once. The picture is a QR code that holds the same secret."""

    secret: str
    picture: str
    flow: str


class EnrolCode(EnrolToken):
    code: Code


class EnrolName(EnrolToken):
    name: Name


class Welcome(BaseModel):
    recovery_codes: list[str]


async def _owner_name(tx: Tx, flow: Flow) -> str:
    if flow.user_id is None:
        return str(flow.data.get("name", ""))
    return str(
        await tx.value("SELECT name FROM identity.user_account WHERE id = :id", id=flow.user_id)
    )


@router.post("/enrol", operation_id="readEnrolment")
async def read_enrolment(body: EnrolToken, run: Run, here: Here) -> Enrolment:
    async with nobody(run) as tx:
        flow = await flows.resume(tx, "enrol", body.token)
        _same_browser(flow, here)
        return Enrolment(
            purpose=flow.data["purpose"], email=flow.data["email"],
            name=await _owner_name(tx, flow), organization=flow.data.get("organization"),
            provider=flow.data["provider"]["kind"] if "provider" in flow.data else None,
        )  # fmt: skip


def _same_browser(flow: Flow, here: Browser) -> None:
    """A provider account waiting to be attached was not proven by the email. Without this,
    someone could have a stranger attach it to the stranger's own new account."""
    if "tie" in flow.data and not here.tied(flow.data["tie"]):
        raise Problem(409, "other_browser", "Open this link in the browser where you started")


@router.post("/enrol/passkey/options", operation_id="offerFirstPasskey")
async def offer_first_passkey(body: EnrolName, run: Run) -> PasskeyOffer:
    async with nobody(run) as tx:
        flow = await flows.resume(tx, "enrol", body.token)
        step, options = await passkeys.offer_new(
            tx, email=flow.data["email"], name=body.name, user_id=flow.user_id,
            account=flow.user_id or UUID(flow.data["account"]), existing=[],
        )  # fmt: skip
        return PasskeyOffer(flow=flows.handle(step), options=options)


@router.post("/enrol/passkey", operation_id="enrolWithPasskey")
async def enrol_with_passkey(body: EnrolPasskey, run: Run, here: Here) -> Welcome:
    before = await here.current()
    async with nobody(run) as tx:
        flow = await flows.resume(tx, "enrol", body.token)
        new = await new_passkey(
            tx, body.flow, body.credential, flow.user_id or UUID(flow.data["account"])
        )
        return await _enrolled(run, tx, here, flow, body.name, [new], ["passkey"], before)


async def new_passkey(tx: Tx, token: str, credential: Credential, account: UUID) -> New:
    step = await flows.resume(tx, "passkey_new", token)
    if step.data["account"] != str(account):
        raise flows.expired()
    external_id, public_key, count = passkeys.check_new(step, credential)
    await flows.finish(tx, step)
    return New("passkey", external_id=external_id, public_key=public_key, sign_count=count)


@router.post("/enrol/password", operation_id="enrolWithPassword")
async def enrol_with_password(body: EnrolPassword, run: Run) -> AppSetup:
    """The first half: a password needs an authenticator app before it counts."""
    async with nobody(run) as tx:
        flow = await flows.resume(tx, "enrol", body.token)
    email = flow.data["email"]
    passwords.check(body.password, email=email, name=body.name)
    made = await passwords.make(body.password)
    secret = totp.new_secret()
    async with nobody(run) as tx:
        flow = await flows.resume(tx, "enrol", body.token)
        flow.data |= {
            "name": body.name,
            "password": made,
            "secret": keys().seal("totp", secret, flow.id).hex(),
        }
        await flows.keep(tx, flow)
    return AppSetup(
        secret=totp.readable(secret), picture=totp.picture(totp.uri(secret, email)), flow=body.token
    )


@router.post("/enrol/code", operation_id="enrolWithCode")
async def enrol_with_code(body: EnrolCode, run: Run, here: Here) -> Welcome:
    """The second half: a code shows that the app has the secret."""
    before = await here.current()
    async with nobody(run) as tx:
        flow = await flows.resume(tx, "enrol", body.token)
        if "secret" not in flow.data:
            raise flows.expired()
        secret = keys().unseal("totp", bytes.fromhex(flow.data["secret"]), flow.id)
        step = totp.matching_step(secret, totp.plain(body.code), None)
        if step is not None:
            new = [
                New("password", secret_hash=flow.data["password"]),
                New("totp", totp_secret=secret, totp_step=step),
            ]
            return await _enrolled(
                run, tx, here, flow, flow.data["name"], new, ["password", "totp"], before
            )
        await flows.fail(tx, flow)
    raise wrong_code()


def wrong_code() -> Problem:
    return Problem(401, "wrong_code", "That code did not work. Codes change every 30 seconds")


@router.post("/enrol/provider", operation_id="enrolWithProvider")
async def enrol_with_provider(body: EnrolName, run: Run, here: Here) -> Welcome:
    before = await here.current()
    async with nobody(run) as tx:
        flow = await flows.resume(tx, "enrol", body.token)
        if "provider" not in flow.data:
            raise flows.expired()
        _same_browser(flow, here)
        kind = flow.data["provider"]["kind"]
        new = New(kind, external_id=flow.data["provider"]["id"])
        return await _enrolled(run, tx, here, flow, body.name, [new], [kind], before)


async def _enrolled(
    run: Runtime, tx: Tx, here: Browser, flow: Flow, name: str, new: list[New],
    methods: list[Method], before: SignedIn | None,
) -> Welcome:  # fmt: skip
    await flows.finish(tx, flow)
    purpose = flow.data["purpose"]
    if purpose == "sign_up":
        user_id = await accounts.create(
            tx, email=flow.data["email"], name=name, user_id=UUID(flow.data["account"])
        )
    else:
        assert flow.user_id is not None  # noqa: S101
        user_id = flow.user_id
        await sessions.act_as(tx, user_id)
        await flows.cancel_all(tx, user_id)
        if purpose == "reset":
            await organizations.finish_reset(tx, user_id, UUID(flow.data["org"]))
            await accounts.forget_methods(tx, user_id)
        else:
            await sessions.end_all(tx, user_id, "reset")
        before = None if before and before.user.id == user_id else before
    for method in new:
        await accounts.add_method(tx, user_id, method)
        if purpose != "sign_up":
            await accounts.announce_change(tx, user_id, "method.added", method.kind)
    # A provider account is recovered at the provider
    by_provider = new[0].kind in NAMES
    codes = [] if by_provider else await accounts.new_recovery_codes(tx, user_id)
    if purpose == "sign_up":
        if "invitation" in flow.data:
            org, invitation = map(UUID, flow.data["invitation"])
            await joining.accept(tx, run.authz, org, invitation)
        await joining.join_automatically(tx, run.authz)
    await here.sign_in(tx, user_id, methods, strong=not by_provider, before=before, confirm=False)
    return Welcome(recovery_codes=codes)


# --- sign-in ----------------------------------------------------------------


class SignIn(Body):
    email: Email
    password: Password


class NextStep(BaseModel):
    flow: str


class SecondFactor(Body):
    flow: Token
    code: Code
    confirm: bool = False


class UsePasskey(Body):
    flow: Token
    credential: Credential
    confirm: bool = Field(
        default=False, description="Prove it is still you, without starting a new session"
    )


@router.post("/password", operation_id="signInWithPassword")
async def sign_in_with_password(body: SignIn, run: Run, here: Here) -> NextStep:
    """The first of two steps. Every account with a password also has a second factor."""
    async with _same_time():
        await _slow_down(run, body.email, here.device)
        return await _check_password(run, body)


async def _check_password(run: Runtime, body: SignIn) -> NextStep:
    user_id = await accounts.check_password(run.db, body.email, body.password)
    async with nobody(run) as tx:
        if user_id:
            return NextStep(
                flow=flows.handle(await flows.begin(tx, "second_factor", user_id=user_id))
            )
        known = await accounts.id_for_email(tx, body.email)
        if known:
            await sessions.act_as(tx, known)
            await sessions.audit_everywhere(tx, known, "session.failed", method="password")
    raise Problem(401, "wrong_credentials", "The email or password is not right")


@router.post("/second-factor", status_code=204, operation_id="finishWithCode")
async def finish_with_code(body: SecondFactor, run: Run, here: Here) -> None:
    before = await here.current()
    async with nobody(run) as tx:
        flow = await flows.resume(tx, "second_factor", body.flow)
        assert flow.user_id is not None  # noqa: S101
        # Whoever knows the password can use up a stranger's tries, but not a known browser's
        known = await accounts.knows_device(
            tx, await accounts.email_of(tx, flow.user_id), here.device
        )
        await count_code(run, f"{flow.user_id} {here.device if known else ''}")
        used = await accounts.check_code(tx, flow.user_id, body.code)
        if used:
            await flows.finish(tx, flow)
            await accounts.touch(tx, flow.user_id, "password")
            await here.sign_in(
                tx, flow.user_id, ["password", used], strong=True, before=before,
                confirm=body.confirm,
            )  # fmt: skip
            return
        await flows.fail(tx, flow)
        await sessions.act_as(tx, flow.user_id)
        await sessions.audit_everywhere(tx, flow.user_id, "session.failed", method="code")
        await tell_of_wrong_codes(run, tx, flow.user_id)
    raise wrong_code()


@router.post("/passkey/options", operation_id="offerPasskeySignIn")
async def offer_passkey_sign_in(run: Run) -> PasskeyOffer:
    await _slow_down(run)
    async with nobody(run) as tx:
        flow, options = await passkeys.offer_use(tx)
        return PasskeyOffer(flow=flows.handle(flow), options=options)


@router.post("/passkey", status_code=204, operation_id="signInWithPasskey")
async def sign_in_with_passkey(body: UsePasskey, run: Run, here: Here) -> None:
    await _slow_down(run)
    before = await here.current()
    async with nobody(run) as tx:
        flow = await flows.resume(tx, "passkey_use", body.flow)
        found = await passkeys.owner(tx, body.credential)
        if found and await passkeys.check_use(tx, flow, body.credential, found):
            await flows.finish(tx, flow)
            await here.sign_in(
                tx, found.user_id, ["passkey"], strong=True, before=before, confirm=body.confirm
            )
            return
        await flows.fail(tx, flow)
        if found:
            await sessions.act_as(tx, found.user_id)
            await sessions.audit_everywhere(tx, found.user_id, "session.failed", method="passkey")
    raise passkeys.refused()


@router.post("/refresh", status_code=204, operation_id="refreshSession")
async def refresh(run: Run, here: Here, response: Response) -> None:
    tokens = await sessions.refresh(run.db, here.refresh_token) if here.refresh_token else None
    if tokens is None:
        # Cookies cannot be cleared on an error, so they are left to run out
        raise Problem(401, "sign_in_required", "Sign in to continue")
    here.keep(tokens)


@router.post("/sign-out", status_code=204, operation_id="signOut")
async def sign_out(session: Session, run: Run, here: Here) -> None:
    await sessions.end(run.db, session.user.id, session.session_id, "sign_out")
    here.clear()


# --- lost access ------------------------------------------------------------


class Prove(EnrolToken):
    code: Code


@router.post("/recover", status_code=202, operation_id="recover")
async def recover(body: EmailOnly, run: Run) -> None:
    """Always the same answer, whether or not there is an account."""
    await _slow_mail(run, body.email, "recover")
    async with _same_time(), nobody(run) as tx:
        user_id = await accounts.id_for_email(tx, body.email)
        if user_id:
            await flows.cancel(tx, "recover", user_id)
        flow = await flows.begin(tx, "recover", user_id=user_id, lasts=flows.HOUR, email=body.email)
        if user_id:
            await mails.queue(tx, "recover", body.email, flow=str(flow.id))


@router.post("/recover/prove", operation_id="proveRecovery")
async def prove_recovery(body: Prove, run: Run) -> NextStep:
    """Holding the mailbox is one factor. A code is the other, so neither is enough alone."""
    async with nobody(run) as tx:
        flow = await flows.resume(tx, "recover", body.token)
        assert flow.user_id is not None  # noqa: S101
        await count_code(run, f"{flow.user_id} recover")
        if await accounts.check_code(tx, flow.user_id, body.code):
            await flows.finish(tx, flow)
            step = await flows.begin(
                tx, "enrol", user_id=flow.user_id, lasts=flows.HOUR,
                purpose="recover", email=flow.data["email"],
            )  # fmt: skip
            return NextStep(flow=flows.handle(step))
        await flows.fail(tx, flow)
        await sessions.act_as(tx, flow.user_id)
        await sessions.audit_everywhere(tx, flow.user_id, "session.failed", method="code")
        await tell_of_wrong_codes(run, tx, flow.user_id)
    raise wrong_code()


# --- invitations ------------------------------------------------------------


class InvitationState(BaseModel):
    organization: str
    org_id: UUID
    email: str
    # join: signed in as the right person. new: no account yet, continue with `flow`
    next: Literal["join", "sign_in", "other_account", "new"]
    flow: str | None = None


@router.post("/invitation", operation_id="openInvitation")
async def open_invitation(body: EnrolToken, run: Run, here: Here) -> InvitationState:
    found = await joining.read_invitation(run.db, body.token)
    if found is None:
        raise flows.expired()
    me = await here.current()
    state = InvitationState(
        organization=found.organization, org_id=found.org_id, email=found.email, next="join"
    )
    if me and me.user.email == found.email:
        return state
    async with nobody(run) as tx:
        if await accounts.id_for_email(tx, found.email):
            return state.model_copy(update={"next": "other_account" if me else "sign_in"})
        # The link came by email to this address, which proves it
        flow = await flows.begin(
            tx, "enrol", lasts=flows.HOUR, purpose="sign_up", email=found.email,
            account=str(uuid7()), organization=found.organization,
            invitation=[str(found.org_id), str(found.id)],
        )  # fmt: skip
        return state.model_copy(update={"next": "new", "flow": flows.handle(flow)})


# --- Google and Microsoft ---------------------------------------------------


class StartProvider(Body):
    # link: add to the account that is signed in. confirm: prove it is still you
    purpose: Literal["sign_in", "link", "confirm"] = "sign_in"
    back: str = Field(default="/", max_length=500, pattern=r"^/([^/\\\s][^\\\s]*)?$")


class GoTo(BaseModel):
    url: str


@router.get("/providers", operation_id="listProviders")
async def list_providers() -> list[ProviderName]:
    return list(providers.enabled())


@router.post("/provider/{name}", operation_id="startProvider")
async def start_provider(name: ProviderName, body: StartProvider, run: Run, here: Here) -> GoTo:
    provider = providers.get(name)
    await _slow_down(run)
    me = await here.current()
    if body.purpose != "sign_in" and me is None:
        raise Problem(401, "sign_in_required", "Sign in to continue")
    if body.purpose == "link" and me:
        ensure_recent(me)
        await ensure_strong(run, me)
    if body.purpose == "confirm" and me:
        async with nobody(run) as tx:
            kinds = {m.kind for m in (await accounts.methods_of(tx, me.user.id)).items}
        # A browser that is still signed in over there proves little. Only for want of better
        if kinds & {"passkey", "password"}:
            raise Problem(409, "use_your_own", "Confirm with your passkey or password")
    made = providers.new_secrets()
    async with nobody(run) as tx:
        flow = await flows.begin(
            tx, "provider", user_id=me.user.id if me and body.purpose != "sign_in" else None,
            provider=name, purpose=body.purpose, back=body.back, tie=here.tie(),
            nonce=made["nonce"], verifier=made["verifier"],
        )  # fmt: skip
    return GoTo(
        url=await provider.address(
            flows.handle(flow), made["nonce"], made["verifier"], fresh=body.purpose == "confirm"
        )
    )


@router.get(
    "/callback/{name}", response_class=RedirectResponse, status_code=303,
    operation_id="finishProvider",
)  # fmt: skip
async def finish_provider(
    name: ProviderName, run: Run, here: Here, state: str = "", code: str = "", error: str = ""
) -> RedirectResponse:
    """The browser arrives here from the provider, so every outcome is a page."""
    provider = providers.get(name)
    before = await here.current()
    try:
        async with nobody(run) as tx:
            flow = await flows.resume(tx, "provider", state)
            if flow.data["provider"] != name or not here.tied(flow.data["tie"]):
                raise flows.expired()
            # Used up before the provider is asked, so a code is never sent twice
            await flows.finish(tx, flow)
        if error or not code:
            return _page(flow, "provider_cancelled")
        profile = await provider.profile(code, flow.data["nonce"], flow.data["verifier"])
        return await _known_or_new(run, here, flow, name, profile, before)
    except Problem as e:
        return RedirectResponse(f"{settings().web_url}/sign-in?problem={e.code}", 303)


def _page(flow: Flow, problem: str | None = None) -> RedirectResponse:
    back = flow.data["back"] if flow.data["purpose"] != "sign_in" or not problem else "/sign-in"
    mark = "&" if "?" in back else "?"
    return RedirectResponse(
        settings().web_url + back + (f"{mark}problem={problem}" if problem else ""), 303
    )


async def _known_or_new(
    run: Runtime, here: Browser, flow: Flow, name: ProviderName, profile: Profile,
    before: SignedIn | None,
) -> RedirectResponse:  # fmt: skip
    async with nobody(run) as tx:
        user_id: UUID | None = await tx.value(
            "SELECT c.user_id FROM identity.credential c JOIN identity.user_account u"
            " ON u.id = c.user_id AND u.deleted_at IS NULL"
            " WHERE c.kind = :kind AND c.external_id = :id",
            kind=name, id=profile.external_id,
        )  # fmt: skip
        if flow.data["purpose"] == "link":
            # Still the same person, still signed in, as when they pressed the button
            if before is None or before.user.id != flow.user_id:
                return _page(flow, "other_person")
            if user_id and user_id != flow.user_id:
                return _page(flow, "method_in_use")
            await sessions.act_as(tx, before.user.id)
            await accounts.add_method(
                tx, before.user.id, New(name, external_id=profile.external_id)
            )
            await accounts.announce_change(tx, before.user.id, "method.added", name)
            return _page(flow)
        if user_id:
            page = _page(flow)
            await accounts.touch(tx, user_id, name)
            await here.sign_in(
                tx, user_id, [name], strong=False, before=before, to=page,
                confirm=flow.data["purpose"] == "confirm",
            )  # fmt: skip
            return page
        if flow.data["purpose"] == "confirm":
            return _page(flow, "other_person")
        try:
            email = _email(profile.email or "")
        except ValueError:
            return _page(flow, "provider_no_email")
        waiting = {"kind": name, "id": profile.external_id}
        if profile.email_proven:
            if await accounts.id_for_email(tx, email):
                # Never joined by email alone: they add it from inside the account
                return _page(flow, "sign_in_first")
            enrol = await flows.begin(
                tx, "enrol", lasts=flows.HOUR, purpose="sign_up", email=email, name=profile.name,
                account=str(uuid7()), provider=waiting, tie=flow.data["tie"],
            )  # fmt: skip
            return RedirectResponse(f"{settings().web_url}/start#{flows.handle(enrol)}", 303)
    await _slow_mail(run, email, "sign-up")
    async with nobody(run) as tx:
        await _mail_sign_up(tx, email, name=profile.name, provider=waiting, tie=flow.data["tie"])
    return RedirectResponse(f"{settings().web_url}/check-email", 303)
