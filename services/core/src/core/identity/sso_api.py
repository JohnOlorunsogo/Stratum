"""Coming in through an organization's own sign-in system, and its settings."""

from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import APIRouter, Query, Response
from fastapi.responses import RedirectResponse
from pydantic import Field, StringConstraints, model_validator

from core.identity import providers, saml, sessions, sso
from core.identity.addresses import Email
from core.identity.auth_api import GoTo, nobody, page_of, slow_down
from core.identity.browser import Browser, Here
from core.identity.flows import Flow, begin, expired, finish, handle, resume
from core.identity.orgs_api import ORG, Admin, AdminReads, Version, inside
from core.identity.providers import PROBLEMS
from core.identity.public import Recently, Session
from core.identity.sso import Company, SingleSignOn, System
from core.kit import audit
from core.kit.api import Body, conflict, etag
from core.kit.config import settings
from core.kit.db import Module
from core.kit.errors import Problem, not_found
from core.kit.outside import fetch
from core.kit.runtime import Run, Runtime

router = APIRouter()
SSO = f"{ORG}/single-sign-on"
Back = Annotated[str, Field(max_length=500, pattern=r"^/([^/\\\s][^\\\s]*)?$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Purpose = Literal["sign_in", "enter", "try"]


class FindSso(Body):
    email: Email
    back: Back = "/"


class GoOn(Body):
    back: Back = "/"
    again: bool = Field(default=False, description="Ask over there to sign in once more")


class SaveSso(Body):
    issuer: Text = Field(description="The address its settings are found under")
    client_id: Text
    client_secret: Text | None = Field(default=None, description="Left out: the one it has")


class SaveSaml(Body):
    """One of the two. An address is read once, now."""

    metadata: str | None = Field(default=None, max_length=300_000, description="As XML")
    metadata_url: Text | None = None

    @model_validator(mode="after")
    def _one(self) -> Self:
        if bool(self.metadata) == bool(self.metadata_url):
            raise ValueError("Give the metadata or its address")
        return self


class SsoChange(Body):
    required: bool = Field(default=False, description="Members get in no other way")
    adds_people: bool = Field(default=True, description="New people become members by it")


# --- the way through --------------------------------------------------------


async def _set_out(
    run: Runtime, here: Browser, org_id: UUID, purpose: Purpose, *,
    user: UUID | None, back: str, fresh: bool = False,
) -> GoTo:  # fmt: skip
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        conn = await sso.known(tx)
    made = providers.new_secrets()
    async with nobody(run) as tx:
        flow = await begin(
            tx, "sso", user_id=user, purpose=purpose, back=back, tie=here.tie(), org=str(org_id),
            version=conn.version, nonce=made["nonce"], verifier=made["verifier"],
        )  # fmt: skip
    url = await conn.provider.address(handle(flow), made["nonce"], made["verifier"], fresh=fresh)
    return GoTo(url=url)


@router.post("/v1/auth/sso", operation_id="startSingleSignOn", tags=["sign-in"])
async def start(body: FindSso, run: Run, here: Here) -> GoTo:
    """Leads to the system that answers for this address, when an organization connected one."""
    await slow_down(run)
    async with nobody(run) as tx:
        org = await sso.of_domain(tx, body.email.rpartition("@")[2])
    if org is None:
        raise Problem(404, "no_single_sign_on", "No organization set this up for your address")
    return await _set_out(run, here, org, "sign_in", user=None, back=body.back)


@router.post("/v1/auth/sso/{org_id}", operation_id="continueSingleSignOn", tags=["sign-in"])
async def go_on(org_id: UUID, body: GoOn, me: Session, run: Run, here: Here) -> GoTo:
    """For someone signed in, whose organization asks for this or offers it."""
    async with run.db.transaction(Module.IDENTITY, org_id=org_id, user_id=me.user.id) as tx:
        may = await tx.value(
            "SELECT true FROM identity.membership m JOIN identity.organization o ON o.id = m.org_id"
            " WHERE m.org_id = :org AND m.user_id = :user AND m.ended_at IS NULL"
            " AND m.role IN ('administrator', 'member') AND o.sso_since IS NOT NULL",
            org=org_id, user=me.user.id,
        )  # fmt: skip
    if not may:
        raise not_found()
    return await _set_out(
        run, here, org_id, "enter", user=me.user.id, back=body.back, fresh=body.again
    )


@router.get(
    "/v1/auth/callback/sso/{org_id}", response_class=RedirectResponse, status_code=303,
    operation_id="finishSingleSignOn", tags=["sign-in"],
)  # fmt: skip
async def arrive(
    org_id: UUID, run: Run, here: Here, state: str = "", code: str = "", error: str = "",
    iss: str | None = None,
    description: Annotated[str, Query(alias="error_description")] = "",
) -> RedirectResponse:  # fmt: skip
    """The browser arrives here from the organization's system, so every outcome is a page."""
    before = await here.current()
    flow: Flow | None = None
    try:
        async with nobody(run) as tx:
            found = await resume(tx, "sso", state)
            # Before the code goes anywhere: it may be meant for another organization's system
            if found.data["org"] != str(org_id) or not here.tied(found.data["tie"]):
                raise expired()
            await finish(tx, found)
        flow = found
        if error or not code:
            raise _why(description)
        if flow.user_id and (before is None or before.user.id != flow.user_id):
            raise Problem(403, "other_person", "That belongs to a different account")
        return await _finish(run, here, flow, code, iss, before)
    except Problem as e:
        if flow is None:
            return RedirectResponse(f"{settings().web_url}/sign-in?problem={e.code}", 303)
        return page_of(flow, e.code)


def _why(said: str) -> Problem:
    """What Polis found wrong. Whoever connects a system has to know what to mend over there."""
    for word, code in (
        ("audience", "sso_audience"), ("expired", "sso_clock"), ("assertion", "sso_signature"),
    ):  # fmt: skip
        if word in said.lower():
            return Problem(400, code, "The answer from the sign-in system does not fit")
    return Problem(400, "provider_cancelled", "Sign-in was cancelled")


async def _finish(
    run: Runtime, here: Browser, flow: Flow, code: str, issuer: str | None,
    before: sessions.SignedIn | None,
) -> RedirectResponse:  # fmt: skip
    org_id = UUID(flow.data["org"])
    async with run.db.transaction(Module.IDENTITY, org_id=org_id) as tx:
        conn = await sso.known(tx)
    if conn.version != flow.data["version"]:
        raise expired()
    if isinstance(conn.provider, Company):
        await conn.provider.spoke(issuer)
    profile = await conn.provider.profile(code, flow.data["nonce"], flow.data["verifier"])
    page = page_of(flow)
    if flow.data["purpose"] == "try":
        async with run.db.transaction(Module.IDENTITY, org_id=org_id, user_id=flow.user_id) as tx:
            await sso.passed_test(tx, conn, profile)
        return page
    async with nobody(run) as tx:
        user = await sso.person(tx, run.authz, conn, profile, before if flow.user_id else None)
        if before and before.user.id == user:
            await sessions.come_through(tx, before.session_id, org_id)
            async with tx.within(org_id):
                await audit.record(tx, "sso.passed", target=user)
        else:
            await here.sign_in(
                tx, user, ["sso"], strong=False, before=before, confirm=False, to=page,
                only_in=org_id,
            )  # fmt: skip
    return page


# --- settings ---------------------------------------------------------------


@router.get(SSO, operation_id="getSingleSignOn", tags=["organization"])
async def read(org: AdminReads, run: Run, response: Response) -> SingleSignOn:
    async with inside(run, org) as tx:
        found = await sso.read(tx)
    response.headers["ETag"] = etag(found.connection.version if found.connection else 0)
    return found


@router.put(SSO, operation_id="saveSingleSignOn", tags=["organization"])
async def save(
    body: SaveSso, org: Admin, _: Recently, version: Version, run: Run, response: Response
) -> SingleSignOn:
    """For owners. If-Match holds 0 the first time. Another system starts untested."""
    if org.role != "owner":
        raise Problem(403, "owners_only", "Only an owner can do that")
    issuer = body.issuer.removesuffix("/.well-known/openid-configuration")
    try:
        await Company(org.org_id, issuer, body.client_id, "").test()
    except PROBLEMS as e:
        raise sso.failed() from e
    async with inside(run, org) as tx:
        after = await sso.save(
            tx, version, System("oidc", issuer, body.client_id, body.client_secret)
        )
        return _said(after, await sso.read(tx), response)


@router.put(f"{SSO}/saml", operation_id="saveSamlSignOn", tags=["organization"])
async def save_saml(
    body: SaveSaml, org: Admin, _: Recently, version: Version, run: Run, response: Response
) -> SingleSignOn:
    """For owners. If-Match holds 0 the first time. The same system again takes on its new
    certificate; another one starts untested."""
    if not settings().offers_saml:
        raise not_found()
    # Before anything changes over at Polis
    async with inside(run, org) as tx:
        if await sso.may_save(tx, version) is None:
            _said(None, await sso.read(tx), response)
    metadata = body.metadata
    if body.metadata_url:
        try:
            metadata = (await fetch(body.metadata_url)).decode()
        except PROBLEMS as e:
            raise sso.failed() from e
    made = await saml.connect(org.org_id, metadata or "")
    async with inside(run, org) as tx:
        after = await sso.save(
            tx, version,
            System("saml", made.entity, made.client_id, made.secret, made.certificate_until),
        )  # fmt: skip
        now = await sso.read(tx)
    if after is None and not (now.connection and now.connection.client_id == made.client_id):
        await saml.forget(made.client_id, made.secret)
    return _said(after, now, response)


@router.patch(SSO, operation_id="changeSingleSignOn", tags=["organization"])
async def change(
    body: SsoChange, org: Admin, _: Recently, version: Version, run: Run, response: Response
) -> SingleSignOn:
    """For owners."""
    given = body.model_dump(include=body.model_fields_set)
    async with inside(run, org) as tx:
        after = await sso.change(
            tx, version, required=given.get("required"), adds_people=given.get("adds_people")
        )
        return _said(after, await sso.read(tx), response)


def _said(after: SingleSignOn | None, now: SingleSignOn, response: Response) -> SingleSignOn:
    version = now.connection.version if now.connection else 0
    if after is None:
        raise conflict(now, version)
    response.headers["ETag"] = etag(version)
    return after


@router.delete(SSO, status_code=204, operation_id="removeSingleSignOn", tags=["organization"])
async def remove(org: Admin, _: Recently, run: Run) -> None:
    """For owners. Whoever only came in this way sets up a way of their own by email."""
    async with inside(run, org) as tx:
        await sso.remove(tx)


@router.post(f"{SSO}/test", operation_id="trySingleSignOn", tags=["organization"])
async def try_it(org: Admin, me: Recently, run: Run, here: Here) -> GoTo:
    """For owners. Goes there and back, and signs nobody in. Once it worked, it can be used."""
    if org.role != "owner":
        raise Problem(403, "owners_only", "Only an owner can do that")
    return await _set_out(
        run, here, org.org_id, "try", user=me.user.id, back=f"/o/{org.org_id}/settings"
    )
