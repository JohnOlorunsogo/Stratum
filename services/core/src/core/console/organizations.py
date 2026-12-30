"""Organizations, as operators see them: names, counts and settings. Content only with leave."""

from collections.abc import Awaitable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.exc import DataError

from core.ai.public import is_open, switched_on
from core.console.staff import Me, Operator, Reason
from core.console.store import Do, Kept, Store
from core.file.public import stored
from core.identity import operator_view
from core.identity.public import head_count
from core.kit.api import Body, if_match
from core.kit.db import Module
from core.kit.errors import Problem, not_found
from core.kit.plans import Plan, Standing, What
from core.kit.rich_text import plain
from core.kit.runtime import Run
from core.kit.taking import Table, page
from core.platform import support
from core.platform.exports import TAKINGS
from core.platform.support import SupportAccess

router = APIRouter(prefix="/api/organizations", tags=["organizations"])

Status = Literal["held", "active", "suspended", "closing", "closed"]
AT_ONCE = 50
ROWS = 50


class Line(BaseModel):
    id: UUID
    name: str
    status: Status
    plan: Plan
    ends_at: datetime | None
    created_at: datetime
    people: int
    held_reason: str | None


class Owner(BaseModel):
    id: UUID
    name: str
    email: str


class Done(BaseModel):
    """A line of the operators' own log."""

    id: UUID
    at: datetime
    # None: by a command on the server
    by: str | None
    action: str
    about_org: UUID | None
    about_name: str | None
    reason: str | None
    detail: dict[str, Any]


class OrgAi(BaseModel):
    # By operators, whether for everyone or only for this one
    open: bool
    # By its own administrators
    on: bool
    in_plan: bool


class Detail(Line):
    guests: int
    stored: int
    # What was agreed apart from the plan
    limits: dict[What, int]
    owners: list[Owner]
    domains: list[str]
    single_sign_on: bool
    second_factor: bool
    version: int
    access: SupportAccess | None
    ai: OrgAi
    done: list[Done]


class Why(Body):
    reason: Reason


class Say(Why):
    # In the email to its owners
    tell: str = Field(min_length=10, max_length=1000)


class Agree(Why):
    plan: Plan
    ends_at: datetime | None
    limits: dict[What, Annotated[int, Field(ge=0, le=10**15)]]


class About(Why):
    user_id: UUID


class TableAbout(BaseModel):
    name: str
    about: str
    columns: list[str]


class Look(Why):
    table: str = Field(max_length=60)
    after: list[str] | None = Field(default=None, max_length=4)


class Seen(BaseModel):
    columns: list[str]
    rows: list[list[str | None]]
    # Where the next page begins. None: that was all
    after: list[str] | None


_LINE = (
    "SELECT o.id, o.name, o.status, o.plan, o.ends_at, o.created_at, o.held_reason,"
    " (SELECT count(*) FROM identity.membership m WHERE m.org_id = o.id AND m.ended_at IS NULL"
    "   AND m.role <> 'guest') AS people"
)
_DONE = (
    "SELECT a.id, a.at, s.name AS by, a.action, a.about_org, o.name AS about_name, a.reason,"
    " a.detail FROM operator.action a LEFT JOIN operator.staff s ON s.id = a.staff_id"
    " LEFT JOIN identity.organization o ON o.id = a.about_org"
)


async def done(do: Do, *, org: UUID | None = None, before: UUID | None = None) -> list[Done]:
    """Newest first."""
    rows = await do.all(
        f"{_DONE} WHERE (CAST(:org AS uuid) IS NULL OR a.about_org = :org)"
        " AND (CAST(:before AS uuid) IS NULL OR a.id < :before) ORDER BY a.id DESC LIMIT :n",
        org=org, before=before, n=AT_ONCE,
    )  # fmt: skip
    return [Done.model_validate(r, from_attributes=True) for r in rows]


@router.get("", operation_id="findOrganizations")
async def find(
    me: Me,
    store: Kept,
    q: Annotated[str, Query(max_length=200)] = "",
    status: Status | None = None,
) -> list[Line]:
    """By a part of the name, an owner's email, a domain, or the id."""
    like = (
        "%" + q.strip().lower().replace("\\", r"\\").replace("%", r"\%").replace("_", r"\_") + "%"
    )
    async with store.begin() as do:
        if q.strip():
            # Of an address only where it is, because this log is kept for good
            await do.write_down(me.id, "organizations.searched", q=q.strip().rpartition("@")[2])
        rows = await do.all(
            f"{_LINE} FROM identity.organization o"  # noqa: S608
            " WHERE (CAST(:status AS text) IS NULL OR o.status = :status)"
            " AND (:q = '' OR lower(o.name) LIKE :like OR CAST(o.id AS text) = :q"
            "  OR EXISTS (SELECT FROM identity.domain d WHERE d.org_id = o.id"
            "     AND d.verified_at IS NOT NULL AND lower(d.name) LIKE :like)"
            "  OR EXISTS (SELECT FROM identity.membership m JOIN identity.user_account u"
            "     ON u.id = m.user_id WHERE m.org_id = o.id AND m.ended_at IS NULL"
            "     AND m.role = 'owner' AND lower(u.email) = :q))"
            # Those that wait for a decision come first
            " ORDER BY (o.status = 'held') DESC, o.created_at DESC LIMIT :n",
            status=status, q=q.strip().lower(), like=like, n=AT_ONCE,
        )  # fmt: skip
    return [Line.model_validate(r, from_attributes=True) for r in rows]


@router.get("/{org_id}", operation_id="getOrganizationDetail")
async def detail(org_id: UUID, me: Me, store: Kept, run: Run) -> Detail:
    async with store.begin() as do:
        o = await do.one(
            f"{_LINE}, o.agreed, o.version, o.sso_since, o.require_second_factor"
            " FROM identity.organization o WHERE o.id = :id",
            id=org_id,
        )
        if o is None:
            raise not_found()
        if not await do.one(
            "SELECT 1 FROM operator.action WHERE staff_id = :me AND about_org = :id"
            " AND action = 'organization.opened' AND at > now() - interval '10 minutes'",
            me=me.id, id=org_id,
        ):  # fmt: skip
            await do.write_down(me.id, "organization.opened", org=org_id)
        owners = await do.all(
            "SELECT u.id, u.name, u.email FROM identity.membership m"
            " JOIN identity.user_account u ON u.id = m.user_id"
            " WHERE m.org_id = :id AND m.role = 'owner' AND m.ended_at IS NULL ORDER BY u.name",
            id=org_id,
        )
        domains = await do.all(
            "SELECT name FROM identity.domain WHERE org_id = :id AND verified_at IS NOT NULL"
            " ORDER BY name",
            id=org_id,
        )
        log = await done(do, org=org_id)
    people, guests = await head_count(run, org_id)
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
        access = await support.now(tx)
    standing = Standing.of(o)
    ai = OrgAi(
        open=await is_open(run, org_id), on=await switched_on(run, org_id),
        in_plan=standing.has("ai") and not standing.over,
    )  # fmt: skip
    return Detail(
        id=o.id, name=o.name, status=o.status, plan=o.plan, ends_at=o.ends_at,
        created_at=o.created_at, held_reason=o.held_reason, people=people, guests=guests,
        stored=await stored(run, org_id), limits=o.agreed, version=o.version, access=access,
        owners=[Owner.model_validate(r, from_attributes=True) for r in owners],
        domains=[d.name for d in domains], single_sign_on=o.sso_since is not None,
        second_factor=o.require_second_factor, ai=ai, done=log,
    )  # fmt: skip


async def _do(
    store: Store, operator: Operator, action: str, org_id: UUID, why: Why, change: Awaitable[Any],
    **about: Any,
) -> None:  # fmt: skip
    """The log first. Then nothing can be done that is not in it, and one that failed says so."""
    async with store.begin() as do:
        await do.write_down(operator.id, action, org=org_id, reason=why.reason, **about)
    try:
        await change
    except Problem as e:
        async with store.begin() as do:
            await do.write_down(operator.id, f"{action}.refused", org=org_id, why=e.code)
        raise


@router.post("/{org_id}/approve", operation_id="approveOrganization", status_code=204)
async def approve(org_id: UUID, body: Why, me: Me, store: Kept, run: Run) -> None:
    change = operator_view.decide(run.db, org_id, approve=True)
    await _do(store, me, "organization.approve", org_id, body, change)


@router.post("/{org_id}/refuse", operation_id="refuseOrganization", status_code=204)
async def refuse(org_id: UUID, body: Why, me: Me, store: Kept, run: Run) -> None:
    change = operator_view.decide(run.db, org_id, approve=False)
    await _do(store, me, "organization.refuse", org_id, body, change)


@router.post("/{org_id}/suspend", operation_id="suspendOrganization", status_code=204)
async def suspend(org_id: UUID, body: Say, me: Me, store: Kept, run: Run) -> None:
    async def change() -> None:
        await operator_view.suspend(run.db, org_id, body.tell)
        async with run.db.transaction(Module.PLATFORM, org_id=org_id) as tx:
            await support.stop(tx)

    await _do(store, me, "organization.suspend", org_id, body, change(), told=body.tell)


@router.post("/{org_id}/reopen", operation_id="reopenOrganization", status_code=204)
async def reopen(org_id: UUID, body: Why, me: Me, store: Kept, run: Run) -> None:
    await _do(store, me, "organization.reopen", org_id, body, operator_view.reopen(run.db, org_id))


@router.put("/{org_id}/limits", operation_id="setLimits", status_code=204)
async def set_limits(
    org_id: UUID, body: Agree, me: Me, store: Kept, run: Run,
    version: Annotated[int, Depends(if_match)],
) -> None:  # fmt: skip
    change = operator_view.agree(
        run.db, org_id, version, plan=body.plan, ends_at=body.ends_at, limits=body.limits
    )
    await _do(
        store, me, "organization.limits", org_id, body, change, plan=body.plan,
        ends_at=body.ends_at, limits=body.limits,
    )  # fmt: skip


async def _owner(store: Store, org_id: UUID, user_id: UUID) -> None:
    """Only owners. Everyone else has someone inside who can help, and who knows them."""
    async with store.begin() as do:
        if not await do.one(
            "SELECT 1 FROM identity.membership WHERE org_id = :org AND user_id = :user"
            " AND role = 'owner' AND ended_at IS NULL",
            org=org_id, user=user_id,
        ):  # fmt: skip
            raise not_found()


@router.post("/{org_id}/reset", operation_id="resetOwner", status_code=204)
async def reset(org_id: UUID, body: About, me: Me, store: Kept, run: Run) -> None:
    """Emails an owner a way back in, once they have shown by another route who they are."""
    await _owner(store, org_id, body.user_id)
    change = operator_view.reset(run.db, org_id, body.user_id)
    await _do(store, me, "owner.reset", org_id, body, change, person=body.user_id)


@router.post("/{org_id}/unlock", operation_id="unlockOwner", status_code=204)
async def unlock(org_id: UUID, body: About, me: Me, store: Kept, run: Run) -> None:
    await _owner(store, org_id, body.user_id)
    change = operator_view.unlock(run.db, org_id, body.user_id)
    await _do(store, me, "owner.unlock", org_id, body, change, person=body.user_id)


# --- content, only while an owner allows it -----------------------------------


@router.post("/{org_id}/ask", operation_id="askToLook", status_code=204)
async def ask(org_id: UUID, body: Say, me: Me, store: Kept, run: Run) -> None:
    async with store.begin() as do:
        # Its owners should not be flooded with these
        if await do.one(
            "SELECT 1 FROM operator.action WHERE about_org = :org AND action = 'content.ask'"
            " AND at > now() - interval '1 hour'",
            org=org_id,
        ):
            raise Problem(429, "asked_already", "They were asked less than an hour ago")
    change = operator_view.ask_to_look(run.db, org_id, body.tell)
    await _do(store, me, "content.ask", org_id, body, change, told=body.tell)


_TABLES: dict[str, tuple[Module, Table]] = {
    t.name: (part.module, t) for part in TAKINGS for t in part.tables
}


@router.get("/{org_id}/tables", operation_id="listTables")
async def tables(org_id: UUID, _: Me) -> list[TableAbout]:
    """What there is to look at. The same for every organization."""
    return [
        TableAbout(name=t.name, about=t.about, columns=[c.name for c in t.columns])
        for _, t in _TABLES.values()
    ]


@router.post("/{org_id}/look", operation_id="lookAtTable")
async def look(org_id: UUID, body: Look, me: Me, store: Kept, run: Run) -> Seen:
    """One page. Each goes on the customer's own audit log, before it is shown."""
    if body.table not in _TABLES:
        raise not_found()
    module, table = _TABLES[body.table]
    if body.after is not None and len(body.after) != len(table.key):
        raise _nowhere()
    async with store.begin() as do:
        if not await do.one(
            "SELECT 1 FROM identity.organization WHERE id = :org AND status = 'active'", org=org_id
        ):
            # Its owners could not end it
            raise Problem(403, "not_allowed", "Only an organization that is open can be looked at")
        await do.write_down(
            me.id, "content.look", org=org_id, reason=body.reason, table=body.table,
            after=body.after,
        )  # fmt: skip
    async with run.db.transaction(Module.PLATFORM, org_id=org_id) as leave:
        # Held until the rows are read, so an owner who ends it knows that nothing comes after
        await support.looked(leave, body.table)
        async with run.db.transaction(module, org_id=org_id) as tx:
            try:
                found, last = await page(tx, table, body.after, ROWS)
            except DataError as e:
                raise _nowhere() from e
    names = [c.name for c in table.columns]
    return Seen(
        columns=names,
        rows=[
            [_say(v, rich=n in table.rich) for n, v in zip(names, r, strict=True)]
            for r in found.rows
        ],
        after=None if last is None else [str(_exact(v)) for v in last],
    )


def _nowhere() -> Problem:
    return Problem(422, "wrong_place", "That is no place in this table")


def _exact(value: Any) -> Any:
    return value.astimezone(UTC).isoformat() if isinstance(value, datetime) else value


def _say(value: Any, *, rich: bool) -> str | None:
    if value is None:
        return None
    if rich:
        return plain(value)
    return str(_exact(value))
