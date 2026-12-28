"""The dashboards of owners and administrators."""

from contextlib import AbstractAsyncContextManager
from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import AfterValidator, ConfigDict

from core.collaboration.public import still_asked_since
from core.identity.public import (
    FirmPeople,
    InOrg,
    OrgContext,
    ToDo,
    firm_people,
    firm_sign_in,
    firm_to_do,
)
from core.kit.api import Body, conflict, etag, if_match
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime
from core.platform import dashboard
from core.platform.dashboard import (
    HOUR_WEEKS,
    OWNERS,
    WEEKS,
    WEEKS_AHEAD,
    Budgets,
    Dashboard,
    DashboardMoney,
    ProjectLine,
    Shared,
    Sharing,
    monday,
)
from core.time_budget.public import budget_uses, hours_of_people, sheets_of_people, to_bill
from core.work.public import days_of, firm_of, projects_of, without_lead

router = APIRouter(prefix="/v1/orgs/{org_id}/dashboard", tags=["dashboard"])
Version = Annotated[int, Depends(if_match)]
WEEK = timedelta(days=7)


def _now(day: date) -> date:
    # Somewhere it is already tomorrow, and somewhere still yesterday
    if abs(day - datetime.now(UTC).date()) > timedelta(days=1):
        raise ValueError("must be today")
    return day


Today = Annotated[date, Query(description="Where the reader is"), AfterValidator(_now)]
AsAdministrator = Annotated[
    bool, Query(description="For owners: only what they share with administrators")
]


def _platform(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.PLATFORM, org_id=org.org_id, user_id=org.user_id)


async def _parts(org: OrgContext, run: Runtime, as_administrator: bool) -> Shared:
    """What of it the caller may see."""
    await run.authz.require_read(org.user_id, "can_administer", f"organization:{org.org_id}")
    # The permission engine may lag a moment behind a lost role. The database does not
    if org.role == "owner" and not as_administrator:
        return OWNERS
    if org.role not in ("owner", "administrator"):
        raise not_found()
    async with _platform(run, org) as tx:
        return await dashboard.sharing(tx)


@router.get("", operation_id="getDashboard")
async def get_dashboard(
    org: InOrg, run: Run, today: Today, as_administrator: AsAdministrator = False
) -> Dashboard:
    """How the organization stands. Counts only projects the caller may open."""
    parts = await _parts(org, run, as_administrator)
    this = monday(today)
    people = await firm_people(run, org.org_id)
    firm = await firm_of(
        run, org, today, weeks=(this - (WEEKS - 1) * WEEK, this),
        ahead=(this, this + WEEKS_AHEAD * WEEK - timedelta(days=1)),
    )  # fmt: skip
    found = Dashboard(
        people=len(people.joined), left_out=firm.left_out, to_do=None, presence=None, sign_in=None,
        timesheets=None, hours=None, projects=None, weeks=None, milestones=None, waiting=None,
    )  # fmt: skip
    if parts.weeks:
        found.weeks = firm.weeks
    if parts.milestones:
        found.milestones = firm.milestones
    if parts.projects or parts.waiting:
        # A task they are asked to approve and to do something about counts once
        turns = {t.task_id: (t.project_id, t.since) for t in firm.turns}
        for a in await still_asked_since(run, org.org_id, [p.id for p in firm.projects]):
            before = turns.get(a.about_id)
            turns[a.about_id] = (a.project_id, min(before[1], a.asked_at) if before else a.asked_at)
        if parts.waiting:
            found.waiting = dashboard.waiting(firm.projects, turns)
        if parts.projects:
            of = [project_id for project_id, _ in turns.values()]
            found.projects = [
                ProjectLine(
                    **p.model_dump(include=set(ProjectLine.model_fields)),
                    gone=dashboard.gone(p, today), waiting=of.count(p.id),
                )
                for p in firm.projects
            ]  # fmt: skip
    await _team(run, org, parts, found, people, firm.ids, this)
    # Where nobody administers but the owners, it is theirs to see to
    if org.role != "owner" or as_administrator or not people.administrators:
        found.to_do = await _to_do(run, org)
    return found


async def _team(
    run: Runtime, org: OrgContext, parts: Shared, found: Dashboard, people: FirmPeople,
    projects: set[UUID], this: date,
) -> None:  # fmt: skip
    last = this - timedelta(days=1)
    if parts.hours:
        first = this - HOUR_WEEKS * WEEK
        worked = await hours_of_people(run, org.org_id, projects, first, last)
        days = await days_of(run, org.org_id, people.joined, first, last)
        found.hours = dashboard.hours(people, worked, days, first, last)
    if parts.timesheets:
        sheets = await sheets_of_people(run, org.org_id, projects, this - WEEK, last)
        found.timesheets = dashboard.timesheets(people, sheets)
    if parts.presence:
        days = await days_of(run, org.org_id, people.joined, this, this + timedelta(days=6))
        found.presence = dashboard.presence(people, days)
    if parts.sign_in:
        found.sign_in = await firm_sign_in(run, org.org_id)


async def _to_do(run: Runtime, org: OrgContext) -> list[ToDo]:
    found = await firm_to_do(run, org.org_id)
    if weak := (await firm_sign_in(run, org.org_id)).weak:
        found.append(ToDo(kind="weak", count=weak))
    if alone := await without_lead(run, org):
        found.append(ToDo(kind="no_lead", count=alone))
    return found


@router.get("/money", operation_id="getDashboardMoney")
async def get_dashboard_money(
    org: InOrg, run: Run, today: Today, as_administrator: AsAdministrator = False
) -> DashboardMoney:
    """Apart from the rest, because it takes longer to add up. Owners see the budgets of all
    projects they may open, and administrators what the owners let them see."""
    parts = await _parts(org, run, as_administrator)
    found = DashboardMoney(budgets=None, to_bill=None)
    budgets = parts.projects and parts.budgets != "off"
    if not budgets and not parts.to_bill:
        return found
    ids = await projects_of(run, org)
    if budgets:
        found.budgets = await budget_uses(run, org.org_id, ids)
        if parts.budgets == "percent":
            for b in found.budgets:
                b.currency = b.used_minor = b.amount_minor = None
    if parts.to_bill:
        found.to_bill = await to_bill(run, org.org_id, ids, today)
    return found


# --- what administrators see ------------------------------------------------


class SharingView(Sharing):
    # Every part is always in the answer
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    administrators: int


class SharingChange(Body):
    presence: bool = True
    sign_in: bool = True
    timesheets: bool = True
    hours: bool = False
    projects: bool = True
    weeks: bool = True
    milestones: bool = True
    waiting: bool = False
    budgets: Budgets = "off"
    to_bill: bool = False


async def _owner(org: InOrg, run: Run) -> OrgContext:
    """Administrators know that there is something to share, so they learn that they may not."""
    await run.authz.require_change(
        org.user_id, "can_own", f"organization:{org.org_id}", visible="can_administer"
    )
    if org.role != "owner":
        raise Problem(403, "not_allowed", "Only owners can do this")
    return org


Owner = Annotated[OrgContext, Depends(_owner)]


async def _view(run: Runtime, org: OrgContext, now: Sharing, response: Response) -> SharingView:
    response.headers["ETag"] = etag(now.version)
    people = await firm_people(run, org.org_id)
    return SharingView(**now.model_dump(), administrators=people.administrators)


@router.get("/sharing", operation_id="getDashboardSharing")
async def get_sharing(org: Owner, run: Run, response: Response) -> SharingView:
    async with _platform(run, org) as tx:
        now = await dashboard.sharing(tx)
    return await _view(run, org, now, response)


@router.patch("/sharing", operation_id="changeDashboardSharing")
async def change_sharing(
    body: SharingChange, org: Owner, run: Run, version: Version, response: Response
) -> SharingView:
    """What administrators see. It holds from the next time they open their dashboard."""
    async with _platform(run, org) as tx:
        after = await dashboard.share(tx, version, body.model_dump(include=body.model_fields_set))
        if after is None:
            now = await dashboard.sharing(tx)
            raise conflict(now, now.version)
    return await _view(run, org, after, response)
