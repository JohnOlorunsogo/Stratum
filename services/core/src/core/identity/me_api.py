"""A person's own account: how they sign in, where they are signed in, what they may join."""

from contextlib import AbstractAsyncContextManager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from core.ai.public import helps_in
from core.identity import (
    accounts,
    flows,
    joining,
    organizations,
    passkeys,
    passwords,
    pictures,
    totp,
)
from core.identity import sessions as session_service
from core.identity.accounts import Methods, New
from core.identity.auth_api import (
    AppSetup,
    Code,
    Credential,
    Name,
    PasskeyOffer,
    Password,
    Token,
    Welcome,
    count_code,
    new_passkey,
    tell_of_wrong_codes,
    wrong_code,
)
from core.identity.browser import Here
from core.identity.former import delete_account
from core.identity.joining import Offer
from core.identity.organizations import Organization
from core.identity.public import Recently, Session, ensure_recent, ensure_strong
from core.identity.sessions import SessionInfo, SignedIn, User
from core.kit.api import Body
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.keys import keys
from core.kit.runtime import Run, Runtime

router = APIRouter(prefix="/v1/me", tags=["account"])


def acting(run: Runtime, me: SignedIn) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.IDENTITY, org_id=None, user_id=me.user.id)


class Me(BaseModel):
    user: User
    # A data address. Null: only their initials
    picture: str | None
    organizations: list[Organization]
    offers: list[Offer]
    # False: only an organization's system said who this is, so the rest of the account stays closed
    own: bool
    # Signed in with two factors, and within the last 10 minutes
    strong: bool
    recent: bool


class NewName(Body):
    name: Name


class NewPicture(Body):
    picture: str = Field(max_length=pictures.LARGEST, description="The file, in base64")


class MyPicture(BaseModel):
    picture: str


class AddPasskey(Body):
    flow: Token
    credential: Credential
    name: str = Field(default="Passkey", min_length=1, max_length=100)


class NewPassword(Body):
    password: Password


class AppCode(Body):
    flow: Token
    code: Code


class OneCode(Body):
    code: Code


@router.get("", operation_id="getMe")
async def get_me(me: Session, run: Run) -> Me:
    belongs = await organizations.of_person(run.db, me)
    offers: list[Offer] = []
    async with acting(run, me) as tx:
        picture = await pictures.own(tx, me.user.id)
        if me.own:
            offers = await joining.offers(tx)
    if not me.own:
        # Where else they are is not for whoever runs this organization's system to know
        belongs = [o for o in belongs if str(o.id) in me.through]
    for o in belongs:
        o.ai = o.role != "guest" and o.need is None and await helps_in(run, o.id)
    return Me(
        user=me.user, picture=picture, organizations=belongs, offers=offers,
        own=me.own, strong=me.strong, recent=me.recent,
    )  # fmt: skip


@router.patch("", operation_id="changeMyName")
async def change_my_name(body: NewName, me: Session, run: Run) -> User:
    """No version needed: only the person themself changes this, and the last one wins."""
    async with acting(run, me) as tx:
        await tx.run(
            "UPDATE identity.user_account SET name = :name, version = version + 1 WHERE id = :id",
            name=body.name, id=me.user.id,
        )  # fmt: skip
    return me.user.model_copy(update={"name": body.name})


@router.put("/picture", operation_id="setMyPicture")
async def set_my_picture(body: NewPicture, me: Session, run: Run) -> MyPicture:
    """Everyone in their organizations sees it, and clients where the person writes to them."""
    await run.limits.hit(pictures.CHANGES, str(me.user.id))
    image = await pictures.make(body.picture)
    async with acting(run, me) as tx:
        return MyPicture(picture=await pictures.put(tx, me.user.id, image))


@router.delete("/picture", status_code=204, operation_id="removeMyPicture")
async def remove_my_picture(me: Session, run: Run) -> None:
    async with acting(run, me) as tx:
        await pictures.remove(tx, me.user.id)


@router.post("/join/{org_id}", operation_id="joinOrganization")
async def join(org_id: UUID, me: Session, run: Run) -> list[Offer]:
    """Take up an invitation or join through the email domain. Returns what is still open."""
    async with acting(run, me) as tx:
        await joining.join(tx, run.authz, org_id)
        return await joining.offers(tx)


class Goodbye(Body):
    # Typed by hand
    email: str = Field(max_length=320)


# --- ways to sign in --------------------------------------------------------


async def _trusted(me: Recently, run: Run) -> SignedIn:
    await ensure_strong(run, me)
    return me


Trusted = Annotated[SignedIn, Depends(_trusted)]


@router.get("/methods", operation_id="listMethods")
async def list_methods(me: Session, run: Run) -> Methods:
    async with acting(run, me) as tx:
        return await accounts.methods_of(tx, me.user.id)


@router.delete("/methods/{method_id}", operation_id="removeMethod")
async def remove_method(method_id: UUID, me: Trusted, run: Run) -> Methods:
    async with acting(run, me) as tx:
        await accounts.remove_method(tx, me.user.id, method_id)
        return await accounts.methods_of(tx, me.user.id)


@router.post("/passkeys/options", operation_id="offerPasskey")
async def offer_passkey(me: Trusted, run: Run) -> PasskeyOffer:
    async with acting(run, me) as tx:
        flow, options = await passkeys.offer_new(
            tx, email=me.user.email, name=me.user.name, account=me.user.id, user_id=me.user.id,
            existing=await accounts.passkeys_of(tx, me.user.id),
        )  # fmt: skip
        return PasskeyOffer(flow=flows.handle(flow), options=options)


@router.post("/passkeys", status_code=201, operation_id="addPasskey")
async def add_passkey(body: AddPasskey, me: Trusted, run: Run) -> Welcome:
    async with acting(run, me) as tx:
        new = await new_passkey(tx, body.flow, body.credential, me.user.id)
        new.name = body.name
        await accounts.add_method(tx, me.user.id, new)
        # The new passkey was just used, with a check of the person: that is two factors
        await session_service.confirm(tx, me.session_id, ["passkey"], strong=True)
        await accounts.announce_change(tx, me.user.id, "method.added", "passkey")
        return Welcome(recovery_codes=await _first_codes(tx, me.user.id))


async def _first_codes(tx: Tx, user_id: UUID) -> list[str]:
    """New codes only for someone who never had any, so the ones they keep go on working."""
    had = await tx.value(
        "SELECT EXISTS (SELECT FROM identity.recovery_code WHERE user_id = :user)", user=user_id
    )
    return [] if had else await accounts.new_recovery_codes(tx, user_id)


@router.put("/password", status_code=204, operation_id="setPassword")
async def set_password(body: NewPassword, me: Trusted, run: Run) -> None:
    passwords.check(body.password, email=me.user.email, name=me.user.name)
    made = await passwords.make(body.password)
    async with acting(run, me) as tx:
        await flows.cancel_all(tx, me.user.id)
        methods = await accounts.methods_of(tx, me.user.id)
        if not any(m.kind == "totp" for m in methods.items):
            raise Problem(409, "app_first", "Set up an authenticator app before a password")
        await accounts.add_method(tx, me.user.id, New("password", secret_hash=made))
        await session_service.end_all(tx, me.user.id, "changed", keep=me.session_id)
        await accounts.announce_change(tx, me.user.id, "method.added", "password")


@router.post("/app", operation_id="offerApp")
async def offer_app(me: Trusted, run: Run) -> AppSetup:
    secret = totp.new_secret()
    async with acting(run, me) as tx:
        flow = await flows.begin(tx, "totp", user_id=me.user.id)
        flow.data["secret"] = keys().seal("totp", secret, flow.id).hex()
        await flows.keep(tx, flow)
    return AppSetup(
        secret=totp.readable(secret), flow=flows.handle(flow),
        picture=totp.picture(totp.uri(secret, me.user.email)),
    )  # fmt: skip


@router.post("/app/confirm", operation_id="addApp")
async def add_app(body: AppCode, me: Trusted, run: Run) -> Welcome:
    async with acting(run, me) as tx:
        flow = await flows.resume(tx, "totp", body.flow)
        if flow.user_id != me.user.id:
            raise flows.expired()
        secret = keys().unseal("totp", bytes.fromhex(flow.data["secret"]), flow.id)
        step = totp.matching_step(secret, totp.plain(body.code), None)
        if step is not None:
            await flows.finish(tx, flow)
            await accounts.add_method(
                tx, me.user.id, New("totp", totp_secret=secret, totp_step=step)
            )
            await session_service.confirm(tx, me.session_id, ["totp"], strong=True)
            await accounts.announce_change(tx, me.user.id, "method.added", "totp")
            return Welcome(recovery_codes=await _first_codes(tx, me.user.id))
        await flows.fail(tx, flow)
    raise wrong_code()


@router.post("/second-factor", status_code=204, operation_id="addSecondFactor")
async def add_second_factor(body: OneCode, me: Session, run: Run) -> None:
    """For someone who signed in with Google or Microsoft and needs more to go on."""
    ensure_recent(me)  # Two factors count together only when both were shown now
    await count_code(run, f"{me.user.id} {me.session_id}")
    async with acting(run, me) as tx:
        used = await accounts.check_code(tx, me.user.id, body.code)
        if used:
            await session_service.strengthen(tx, me.session_id, used)
            return
        await tell_of_wrong_codes(run, tx, me.user.id)
        await session_service.audit_everywhere(tx, me.user.id, "session.failed", method="code")
    raise wrong_code()


@router.post("/recovery-codes", operation_id="makeRecoveryCodes")
async def make_recovery_codes(me: Trusted, run: Run) -> Welcome:
    """Replaces the old ones."""
    async with acting(run, me) as tx:
        codes = await accounts.new_recovery_codes(tx, me.user.id)
        await accounts.announce_change(tx, me.user.id, "recovery_codes.created", "recovery_codes")
        return Welcome(recovery_codes=codes)


# --- sessions ---------------------------------------------------------------


@router.get("/sessions", operation_id="listSessions")
async def list_sessions(me: Session, run: Run) -> list[SessionInfo]:
    return await session_service.of(run.db, me)


@router.delete("/sessions/{session_id}", status_code=204, operation_id="endSession")
async def end_session(session_id: UUID, me: Session, run: Run, here: Here) -> None:
    if not await session_service.end(run.db, me.user.id, session_id, "ended_by_user"):
        raise not_found()
    if session_id == me.session_id:
        here.clear()


@router.post("/sessions/end-others", status_code=204, operation_id="endOtherSessions")
async def end_other_sessions(me: Session, run: Run) -> None:
    async with acting(run, me) as tx:
        await session_service.end_all(tx, me.user.id, "ended_by_user", keep=me.session_id)


# --- leaving for good -------------------------------------------------------


@router.post("/deletion", status_code=204, operation_id="deleteMyAccount")
async def delete_me(body: Goodbye, me: Trusted, run: Run, here: Here) -> None:
    """What they did for an organization stays there, under "Former member". The rest is gone."""
    if body.email.strip().lower() != me.user.email:
        raise Problem(422, "wrong_email", "That is not the email address of this account",
                      field="email")  # fmt: skip
    async with acting(run, me) as tx:
        await delete_account(tx, run.authz)
    here.clear()
