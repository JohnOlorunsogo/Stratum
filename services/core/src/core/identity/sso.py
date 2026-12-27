"""An organization's own sign-in system, through OpenID Connect or SAML.

What it says about someone counts in that organization only. The session it opens enters no other,
and cannot touch the person's account. Owners never come in through it. So whoever runs the system,
or gets hold of it, has what the organization's members have there, and nothing beyond.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, ClassVar, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, Field

from core.identity import accounts, api_keys, joining, mails, saml, sessions, standing
from core.identity.addresses import a_name, an_email
from core.identity.flows import expired
from core.identity.organizations import (
    ORG_CHANGED,
    add_member,
    administer,
    detail,
    only_owners,
    org_of,
)
from core.identity.providers import PROBLEMS, Profile, Provider
from core.identity.providers import failed as provider_failed
from core.identity.saml import SamlAddresses
from core.identity.sessions import SignedIn
from core.kit import audit, events
from core.kit.authz import Authz
from core.kit.db import Tx
from core.kit.errors import Problem, not_found
from core.kit.events import EventData
from core.kit.keys import keys
from core.kit.outside import check, fetch_json

GOOGLE = "https://accounts.google.com"


class Connection(BaseModel):
    kind: Literal["oidc", "saml"]
    issuer: str
    client_id: str
    adds_people: bool
    required: bool
    # It is used from the first test that worked
    tested_at: datetime | None
    tested_as: str | None
    certificate_until: datetime | None = Field(description="Of a SAML system, when it said so")
    version: int


class SingleSignOn(BaseModel):
    connection: Connection | None
    # What the other system has to be told
    redirect_url: str
    saml: SamlAddresses | None = Field(description="The same for SAML, where it is on offer")
    # Verified, so people at them can come through it
    domains: list[str]


@dataclass(frozen=True)
class Known:
    """A connection with all it takes to use it."""

    org_id: UUID
    version: int
    kind: Literal["oidc", "saml"]
    adds_people: bool
    provider: Provider


class Company(Provider):
    """An address that a customer typed, so every call to it goes through `kit.outside`."""

    algorithms: ClassVar = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384"]

    def __init__(self, org_id: UUID, issuer: str, client_id: str, secret: str) -> None:
        super().__init__("sso", client_id, secret, issuer)
        self._org = org_id

    @property
    def redirect(self) -> str:
        return saml.back_to(self._org)

    async def spoke(self, issuer: str | None) -> None:
        """A provider may say who it is when it sends someone back. Then it has to be this one."""
        try:
            await self._load()
        except PROBLEMS as e:
            raise provider_failed() from e
        says = self._about.get("authorization_response_iss_parameter_supported") is True
        if (issuer or says) and issuer != self._issuer:
            raise Problem(400, "provider_failed", "Someone else answered than was asked")

    async def _get(self, url: str) -> dict[str, Any]:
        return await fetch_json(url)

    async def _load(self, *, again: bool = False) -> None:
        await super()._load(again=again)
        if self._about["issuer"] != self._issuer:
            # Such as an address shared by all customers of a provider, where anyone can sign in
            raise ValueError("speaks for another issuer")
        for name in ("authorization_endpoint", "token_endpoint"):
            check(self._about[name])

    async def _trade(self, form: dict[str, str]) -> dict[str, Any]:
        ways = self._about.get("token_endpoint_auth_methods_supported", ["client_secret_basic"])
        url = self._about["token_endpoint"]
        if "client_secret_post" in ways:
            more = {"client_id": self._id, "client_secret": self._secret}
            return await fetch_json(url, form=form | more)
        return await fetch_json(url, form=form, auth=(self._id, self._secret))

    def _prompt(self, *, fresh: bool) -> dict[str, str]:
        return {"prompt": "login"} if fresh else {}

    async def test(self) -> None:
        """Whether there is such a system at all."""
        await self._load()

    def _read(self, claims: dict[str, Any]) -> Profile:
        if claims.get("azp", self._id) != self._id:
            raise ValueError("made for another application")
        subject = str(claims["sub"])
        if not 0 < len(subject) <= 500:
            raise ValueError("no usable id")
        email = str(claims.get("email") or "").lower()
        if not email and urlsplit(self._issuer).hostname == "login.microsoftonline.com":
            # Always at a domain that the company proved to Microsoft. Elsewhere people may
            # choose this name themselves
            email = str(claims.get("preferred_username") or "").lower()
        proven = claims.get("email_verified", True) in (True, "true")
        if self._issuer == GOOGLE:
            # Anyone can have a Google account under any address. Only this marks a company's own
            proven = proven and str(claims.get("hd", "")).lower() == email.rpartition("@")[2]
        name = str(claims.get("name") or "").strip()[:200]
        return Profile(subject, email or None, proven, name)


def failed() -> Problem:
    return Problem(
        422, "sso_not_found", "There is no sign-in system at this address, or it did not answer"
    )


# --- setting it up ----------------------------------------------------------


async def read(tx: Tx) -> SingleSignOn:
    row = await tx.one(
        "SELECT s.*, o.require_sso AS required FROM identity.sso s"
        " JOIN identity.organization o ON o.id = s.org_id WHERE s.org_id = :org",
        org=org_of(tx),
    )
    return SingleSignOn(
        connection=Connection.model_validate(row, from_attributes=True) if row else None,
        redirect_url=saml.back_to(org_of(tx)),
        saml=saml.addresses(),
        domains=[d.name for d in await joining.domains(tx) if d.verified],
    )


async def _settings_of_everyone(tx: Tx, **values: object) -> None:
    """What each request looks at. Screens that are open check again whether they may be."""
    sets = ", ".join(f"{name} = :{name}" for name in values)
    version = await tx.value(
        f"UPDATE identity.organization SET {sets}, version = version + 1"  # noqa: S608
        " WHERE id = :org RETURNING version",
        org=org_of(tx), **values,
    )  # fmt: skip
    await events.emit(
        tx, ORG_CHANGED, subject=org_of(tx), key=org_of(tx),
        data=EventData(version=version, changed=sorted(values)),
    )  # fmt: skip


async def _tell_owners(tx: Tx, what: str) -> None:
    assert tx.user_id is not None  # noqa: S101
    org = await detail(tx)
    by = await tx.value("SELECT name FROM identity.user_account WHERE id = :id", id=tx.user_id)
    for owner in await tx.all(
        "SELECT u.email FROM identity.membership m JOIN identity.user_account u"
        " ON u.id = m.user_id WHERE m.org_id = :org AND m.ended_at IS NULL AND m.role = 'owner'",
        org=org_of(tx),
    ):
        await mails.queue(
            tx, "sso_changed", owner.email, org=org.name, org_id=str(org.id), by=by, what=what
        )


async def _owner(tx: Tx) -> None:
    """Whoever sets this up decides who can be anyone here. That is for owners."""
    only_owners(await administer(tx))


@dataclass(frozen=True)
class System:
    kind: Literal["oidc", "saml"]
    issuer: str
    client_id: str
    secret: str | None
    certificate_until: datetime | None = None


async def may_save(tx: Tx, version: int) -> SingleSignOn | None:
    """What there is now. `version` is 0 the first time. None when someone else was first."""
    await _owner(tx)
    was = await read(tx)
    if version != (was.connection.version if was.connection else 0):
        return None
    if not was.domains:
        raise Problem(409, "sso_needs_domain", "Verify a domain of your organization first")
    return was


async def forget_system(tx: Tx) -> None:
    """Polis need not know the system any longer that is about to go."""
    row = await tx.one(
        "SELECT client_id, sealed_secret FROM identity.sso WHERE org_id = :org AND kind = 'saml'",
        org=org_of(tx),
    )
    if row:
        secret = keys().unseal("sso", row.sealed_secret, org_of(tx)).decode()
        tx.after_commit(lambda: saml.forget(row.client_id, secret))


async def save(tx: Tx, version: int, new: System) -> SingleSignOn | None:
    """None when someone else changed it first."""
    was = await may_save(tx, version)
    if was is None:
        return None
    now, secret = was.connection, new.secret
    same = now is not None and (
        (now.kind, now.issuer, now.client_id) == (new.kind, new.issuer, new.client_id)
    )
    if secret is None:
        if not same:
            raise Problem(422, "sso_needs_secret", "Give the client secret as well")
        return was
    sealed = keys().seal("sso", secret.encode(), org_of(tx))
    if same:
        # Only a new secret or certificate. Everyone stays who they are
        await tx.run(
            "UPDATE identity.sso SET sealed_secret = :sealed, certificate_until = :until,"
            "   version = version + 1 WHERE org_id = :org",
            sealed=sealed, until=new.certificate_until, org=org_of(tx),
        )  # fmt: skip
    else:
        await forget_system(tx)
        # The ids of people in one system say nothing in another
        await tx.run("DELETE FROM identity.sso_person WHERE org_id = :org", org=org_of(tx))
        await api_keys.end_through_sso(tx)
        await tx.run(
            "INSERT INTO identity.sso"
            " (org_id, kind, issuer, client_id, sealed_secret, certificate_until)"
            " VALUES (:org, :kind, :issuer, :client, :sealed, :until)"
            " ON CONFLICT (org_id) DO UPDATE SET kind = excluded.kind, issuer = excluded.issuer,"
            "   client_id = excluded.client_id, sealed_secret = excluded.sealed_secret,"
            "   certificate_until = excluded.certificate_until,"
            "   tested_at = NULL, tested_as = NULL, version = sso.version + 1",
            org=org_of(tx), kind=new.kind, issuer=new.issuer, client=new.client_id,
            sealed=sealed, until=new.certificate_until,
        )  # fmt: skip
        await _settings_of_everyone(tx, sso_since=None, require_sso=False)
    host = urlsplit(new.issuer).hostname or new.issuer[:200]
    renewed = "secret" if new.kind == "oidc" else "certificate"
    await audit.record(
        tx, "sso.saved", target=org_of(tx), kind="organization",
        system=host, what=renewed if same else "system",
    )  # fmt: skip
    await _tell_owners(tx, f"a new {renewed} for {host}" if same else f"it now uses {host}")
    return await read(tx)


async def change(
    tx: Tx, version: int, *, required: bool | None, adds_people: bool | None
) -> SingleSignOn | None:
    await _owner(tx)
    was = await read(tx)
    now = was.connection
    if now is None:
        raise not_found()
    if now.version != version:
        return None
    required = now.required if required is None else required
    adds_people = now.adds_people if adds_people is None else adds_people
    if required and not now.tested_at:
        raise Problem(409, "sso_untested", "Try it yourself first, so nobody is locked out")
    if (required, adds_people) == (now.required, now.adds_people):
        return was
    if (required and not now.required) or (adds_people and not now.adds_people):
        # Asking for less of it stays possible on every plan, so nobody is shut out
        (await standing.of(tx)).allow("saveSingleSignOn")
    await tx.run(
        "UPDATE identity.sso SET adds_people = :adds, version = version + 1 WHERE org_id = :org",
        adds=adds_people, org=org_of(tx),
    )  # fmt: skip
    if required != now.required:
        await _settings_of_everyone(tx, require_sso=required)
        await _tell_owners(
            tx, "members must use it" if required else "members may get in another way"
        )
    await audit.record(
        tx, "sso.changed", target=org_of(tx), kind="organization",
        required=str(required).lower(), adds_people=str(adds_people).lower(),
    )  # fmt: skip
    return await read(tx)


async def remove(tx: Tx) -> None:
    await _owner(tx)
    await forget_system(tx)
    if not await tx.run("DELETE FROM identity.sso WHERE org_id = :org", org=org_of(tx)):
        raise not_found()
    await tx.run("DELETE FROM identity.sso_person WHERE org_id = :org", org=org_of(tx))
    await api_keys.end_through_sso(tx)
    await _settings_of_everyone(tx, sso_since=None, require_sso=False)
    await audit.record(tx, "sso.removed", target=org_of(tx), kind="organization")
    await _tell_owners(tx, "it was removed")


# --- coming through it ------------------------------------------------------


async def of_domain(tx: Tx, domain: str) -> UUID | None:
    found: UUID | None = await tx.value("SELECT identity.org_with_sso(:at)", at=domain)
    return found


async def known(tx: Tx) -> Known:
    row = await tx.one("SELECT * FROM identity.sso WHERE org_id = :org", org=org_of(tx))
    if row is None:
        raise not_found()
    secret = keys().unseal("sso", row.sealed_secret, org_of(tx)).decode()
    provider: Provider
    if row.kind == "saml":
        provider = saml.Bridge(org_of(tx), row.client_id, secret)
    else:
        provider = Company(org_of(tx), row.issuer, row.client_id, secret)
    return Known(org_of(tx), row.version, row.kind, row.adds_people, provider)


async def _still(tx: Tx, conn: Known) -> None:
    """It answered for the system that was connected then. Nobody can change it from here on."""
    version = await tx.value(
        "SELECT version FROM identity.sso WHERE org_id = :org FOR SHARE", org=org_of(tx)
    )
    if version != conn.version:
        raise expired()


async def passed_test(tx: Tx, conn: Known, profile: Profile) -> None:
    await _owner(tx)
    await _still(tx, conn)
    await tx.run(
        "UPDATE identity.sso SET tested_at = now(), tested_as = :who WHERE org_id = :org",
        who=(profile.email or profile.external_id)[:320], org=org_of(tx),
    )  # fmt: skip
    if not await tx.value(
        "SELECT sso_since IS NOT NULL FROM identity.organization WHERE id = :org", org=org_of(tx)
    ):
        await _settings_of_everyone(tx, sso_since=await tx.value("SELECT now()"))
    await audit.record(tx, "sso.tested", target=org_of(tx), kind="organization")


async def person(
    tx: Tx, authz: Authz, conn: Known, profile: Profile, asked: SignedIn | None
) -> UUID:
    """Who this is, as a member of the organization. `tx` is outside any organization, and acts
    as this person afterwards. `asked` is whoever was signed in when they set out."""
    async with tx.within(conn.org_id):
        await _still(tx, conn)
        user: UUID | None = await tx.value(
            "SELECT user_id FROM identity.sso_person WHERE org_id = :org AND subject = :subject",
            org=conn.org_id, subject=profile.external_id,
        )  # fmt: skip
        ours = {d.name for d in await joining.domains(tx) if d.verified}
    new = user is None
    if user is None:
        user = await _by_email(tx, profile, ours, asked)
    if asked and user != asked.user.id:
        raise Problem(403, "other_person", "That belongs to a different account")
    await sessions.act_as(tx, user)
    email = await accounts.email_of(tx, user)
    async with tx.within(conn.org_id):
        await _belongs(tx, authz, conn, user, email)
        if new:
            await _may_replace(tx, conn, user, asked)
            await tx.run(
                "DELETE FROM identity.sso_person WHERE org_id = :org AND user_id = :user",
                org=conn.org_id, user=user,
            )  # fmt: skip
            await tx.run(
                "INSERT INTO identity.sso_person (org_id, subject, user_id)"
                " VALUES (:org, :subject, :user)",
                org=conn.org_id, subject=profile.external_id, user=user,
            )  # fmt: skip
        else:
            await tx.run(
                "UPDATE identity.sso_person SET seen_at = now() WHERE org_id = :org"
                " AND user_id = :user",
                org=conn.org_id, user=user,
            )  # fmt: skip
    return user


async def _may_replace(tx: Tx, conn: Known, user: UUID, asked: SignedIn | None) -> None:
    """A second account over there with someone's address is not yet that person: in many systems
    people can change their own. What SAML says of an address comes from the system itself, and
    some give everyone a new id each time."""
    if conn.kind == "saml" or (asked and asked.own):
        return
    if await tx.value(
        "SELECT true FROM identity.sso_person WHERE org_id = :org AND user_id = :user",
        org=conn.org_id, user=user,
    ):  # fmt: skip
        raise Problem(
            403, "sso_other_account",
            "Another account over there belongs to you here. Sign in your own way first, then"
            " come through your organization again",
        )  # fmt: skip


async def _by_email(tx: Tx, profile: Profile, ours: set[str], asked: SignedIn | None) -> UUID:
    """The first time. The organization answers for addresses at its own domains, no others."""
    try:
        email = an_email(profile.email or "")
    except ValueError:
        email = ""
    if not (profile.email_proven and email.rpartition("@")[2] in ours):
        if asked and asked.own:
            return asked.user.id  # They proved who they are here and there, so both are theirs
        raise Problem(403, "sso_address", "That address is not at a domain of the organization")
    found = await accounts.id_for_email(tx, email)
    if found:
        return found
    if asked:
        # Only a word of another organization's system may stand behind this session
        if not asked.own:
            raise Problem(403, "other_person", "That belongs to a different account")
        return asked.user.id
    try:
        name = a_name(profile.name)
    except Problem:
        name = email.partition("@")[0]
    return await accounts.create(tx, email=email, name=name)


async def _belongs(tx: Tx, authz: Authz, conn: Known, user: UUID, email: str) -> None:
    was = await tx.one(
        "SELECT role, ended_at FROM identity.membership WHERE org_id = :org AND user_id = :user",
        org=conn.org_id, user=user,
    )  # fmt: skip
    if was and was.ended_at is None:
        if was.role == "owner":
            raise Problem(403, "sso_owner", "Owners sign in with their own passkey or password")
        if was.role == "guest":
            raise Problem(403, "sso_guest", "You are here as a client. Sign in your own way")
        return
    invitation = await tx.value(
        "SELECT id FROM identity.invitation WHERE org_id = :org AND email = :email"
        " AND role <> 'guest' AND accepted_at IS NULL AND withdrawn_at IS NULL"
        " AND expires_at > now()",
        org=conn.org_id, email=email,
    )  # fmt: skip
    if invitation:
        await joining.accept(tx, authz, conn.org_id, invitation)
    elif was or not conn.adds_people:
        # Whoever was removed does not walk back in
        raise Problem(403, "sso_not_member", "Ask an administrator to invite you")
    else:
        await add_member(tx, authz, user, "member", [], how="sso")
