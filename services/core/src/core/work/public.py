"""What other parts may use from the work module."""

from collections.abc import Awaitable, Callable, Collection
from datetime import date, timedelta
from uuid import UUID

from pydantic import BaseModel

from core.identity.public import OrgContext, guest_invitations, team_people, teams_of
from core.kit.api import conflict
from core.kit.db import Module
from core.kit.errors import Problem, not_found
from core.kit.events import Envelope
from core.kit.mine import Mine, mine
from core.kit.runtime import Runtime
from core.work import calendars, firm, grants, members, news, portal, projects, tasks
from core.work.base import Stale, hold, work
from core.work.firm import Milestone, Standing, Turn, WeekOfWork
from core.work.happenings import PROJECT_CHANGED, PROJECT_PURGED, TASK_PURGED
from core.work.news import ProjectNews
from core.work.portal import ClientItem, ClientProject
from core.work.taking import TAKING

__all__ = [
    "PROJECT_CHANGED",
    "PROJECT_PURGED",
    "TAKING",
    "TASK_PURGED",
    "ClientItem",
    "ClientProject",
    "Days",
    "DueTask",
    "Firm",
    "Milestone",
    "ProjectFacts",
    "ProjectNews",
    "Standing",
    "TaskFacts",
    "Turn",
    "WeekOfWork",
    "about_person",
    "approvers",
    "client_items",
    "client_names",
    "client_projects",
    "client_sees",
    "clients_on",
    "days_of",
    "due_tasks",
    "firm_of",
    "has_clients",
    "last_event_number",
    "leaders",
    "may_post_status",
    "news_of",
    "project_ends_access",
    "project_facts",
    "project_ids",
    "project_people",
    "projects_of",
    "share_milestone",
    "task_facts",
    "task_people",
    "without_lead",
]  # fmt: skip


async def last_event_number(run: Runtime, org_id: UUID, project_id: UUID) -> int | None:
    """None when the organization has no such project."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        if await projects.get(tx, project_id) is None:
            return None
        return await projects.last_event_number(tx, project_id)


def project_ends_access(event: Envelope) -> str | None:
    """The project that may just have closed to someone."""
    return event.subject if grants.changes_access(event) else None


class ProjectFacts(BaseModel):
    id: UUID
    code: str
    name: str
    client_id: UUID | None
    client_name: str | None
    client_currency: str | None
    archived: bool


class TaskFacts(BaseModel):
    id: UUID
    project_id: UUID
    number: int
    title: str
    status: str
    due_on: date | None
    milestone: bool
    client_visible: bool
    waits_for_client: bool
    cancelled: bool


async def project_facts(
    run: Runtime, org_id: UUID, ids: Collection[UUID]
) -> dict[UUID, ProjectFacts]:
    """Those of these projects that are not deleted. Show them only to who may see them."""
    if not ids:
        return {}
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT p.id, p.code, p.name, p.client_id, c.name AS client_name,"
            "   c.currency AS client_currency, p.archived_at IS NOT NULL AS archived"
            " FROM work.project p LEFT JOIN work.client c"
            "   ON c.org_id = p.org_id AND c.id = p.client_id"
            " WHERE p.org_id = :org AND p.id = ANY(:ids) AND p.deleted_at IS NULL",
            org=org_id, ids=list(ids),
        )  # fmt: skip
    return {r.id: ProjectFacts.model_validate(r, from_attributes=True) for r in rows}


async def may_post_status(run: Runtime, org: OrgContext, project_id: UUID) -> None:
    """Refuses everyone but its leads, and all of them once it is archived."""
    teams = await members.require_lead(run, org, project_id)
    async with work(run, org) as tx:
        await hold(tx, project_id, "KEY SHARE")
        # The permission engine may lag a moment behind a lost role
        if not await members.leads(tx, project_id, org.user_id, teams):
            raise Problem(403, "not_allowed", "Your role does not allow this")


async def news_of(run: Runtime, org_id: UUID, project_id: UUID, today: date) -> ProjectNews | None:
    """Since its last status. `today` is where the reader is. Show it only to who may see the
    inside of the project."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        return await news.of_project(tx, project_id, today)


async def task_facts(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> dict[UUID, TaskFacts]:
    """Those of these tasks that are not deleted. Show them only to who may see their project."""
    if not ids:
        return {}
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT t.id, t.project_id, t.number, t.title, s.name AS status, t.due_on, t.milestone,"
            "   t.client_visible, t.waits_for_client, s.category = 'cancelled' AS cancelled"
            " FROM work.task t JOIN work.workflow_status s"
            "   ON s.org_id = t.org_id AND s.id = t.status_id"
            " WHERE t.org_id = :org AND t.id = ANY(:ids) AND t.deleted_at IS NULL",
            org=org_id, ids=list(ids),
        )  # fmt: skip
    return {r.id: TaskFacts.model_validate(r, from_attributes=True) for r in rows}


async def places_of(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> dict[UUID, UUID]:
    """The projects these tasks are in, those in the trash too."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT id, project_id FROM work.task WHERE org_id = :org AND id = ANY(:ids)",
            org=org_id, ids=list(ids),
        )  # fmt: skip
    return {r.id: r.project_id for r in rows}


async def projects_of(run: Runtime, org: OrgContext, *, mine: bool = False) -> set[UUID]:
    """The projects whose inside this person may see. With `mine`, only those they are on, and not
    archived."""
    teams = await teams_of(run, org.org_id, org.user_id)
    async with run.db.transaction(Module.WORK, org_id=org.org_id, user_id=org.user_id) as tx:
        rows = await tx.all(
            "SELECT p.id FROM work.project p WHERE p.org_id = :org AND p.deleted_at IS NULL"  # noqa: S608
            f" AND {projects.MAY_SEE} AND NOT (:mine AND p.archived_at IS NOT NULL)",
            org=org.org_id, person=org.user_id, teams=teams, mine=mine,
            open=org.role != "guest" and not mine,
        )  # fmt: skip
    seen = await run.authz.which(
        org.user_id, "can_view_internal", [f"project:{r.id}" for r in rows]
    )
    return {UUID(o.removeprefix("project:")) for o in seen}


async def project_people(run: Runtime, org_id: UUID, project_id: UUID) -> set[UUID]:
    """Everyone on it, through a team or not."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT principal_kind, principal_id FROM work.project_member"
            " WHERE org_id = :org AND project_id = :p",
            org=org_id, p=project_id,
        )  # fmt: skip
    teams = {r.principal_id for r in rows if r.principal_kind == "team"}
    in_teams = (await team_people(run, org_id, teams)).values()
    return {r.principal_id for r in rows if r.principal_kind == "user"}.union(*in_teams)


async def leaders(run: Runtime, org_id: UUID, project_id: UUID) -> set[UUID]:
    """Who leads or manages it, through a team or not."""
    return await _of_roles(run, org_id, ("lead", "manager"), project_id)


async def task_people(run: Runtime, org_id: UUID, task_id: UUID) -> set[UUID]:
    """Its owner and contributors, unless it is deleted."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT owner_id AS id FROM work.task"
            " WHERE org_id = :org AND id = :task AND deleted_at IS NULL AND owner_id IS NOT NULL"
            " UNION SELECT c.user_id FROM work.task_contributor c"
            " JOIN work.task t ON t.org_id = c.org_id AND t.id = c.task_id"
            " WHERE c.org_id = :org AND c.task_id = :task AND t.deleted_at IS NULL",
            org=org_id, task=task_id,
        )  # fmt: skip
    return {r.id for r in rows}


async def clients_on(run: Runtime, org_id: UUID, project_id: UUID) -> set[UUID]:
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        return {m.principal_id for m in await members.rows(tx, project_id) if m.role == "client"}


async def has_clients(run: Runtime, org_id: UUID, project_id: UUID) -> bool:
    """Someone there to ask, or invited to be."""
    if await clients_on(run, org_id, project_id):
        return True
    return bool(await guest_invitations(run, org_id, project_id))


async def share_milestone(
    run: Runtime, org: OrgContext, task_id: UUID, check: Callable[[UUID], Awaitable[None]]
) -> TaskFacts:
    """Shows it to the clients of its project. `check` refuses who may not, by project."""
    for last in (False, False, True):
        async with work(run, org) as tx:
            task = await tasks.get(tx, task_id)
        if task is None:
            raise not_found()
        await check(task.project_id)
        if not task.milestone:
            raise Problem(422, "not_a_milestone", "Clients approve milestones and files")
        try:
            async with work(run, org) as tx:
                await tasks.change(tx, task, task.version, {"client_visible": True}, ())
            break
        except Stale as e:
            if last:
                raise conflict(e.current, e.version) from e
    return (await task_facts(run, org.org_id, [task_id]))[task_id]


async def client_projects(
    run: Runtime, org: OrgContext, ids: Collection[UUID] | None = None
) -> list[ClientProject]:
    """As clients see them: those the caller is the client of, or these, which the caller must be
    allowed to see."""
    async with work(run, org) as tx:
        if ids is None:
            mine = await portal.of_client(tx, org.user_id)
            seen = await run.authz.which(org.user_id, "can_view", [f"project:{p}" for p in mine])
            ids = [UUID(o.removeprefix("project:")) for o in seen]
        return await portal.projects(tx, ids)


async def client_items(run: Runtime, org_id: UUID, project_id: UUID) -> list[ClientItem]:
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        return await portal.items(tx, project_id)


async def client_sees(run: Runtime, org_id: UUID, project_id: UUID, task_id: UUID) -> bool:
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        return await portal.is_shared(tx, project_id, task_id)


class DueTask(BaseModel):
    id: UUID
    project_id: UUID
    due_on: date


async def due_tasks(
    run: Runtime, org_id: UUID, user_id: UUID, first: date, last: date
) -> list[DueTask]:
    """What this person still has to do by a day in this range, in projects that are going on."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT t.id, t.project_id, t.due_on FROM work.task t"
            " JOIN work.workflow_status s ON s.org_id = t.org_id AND s.id = t.status_id"
            " JOIN work.project p ON p.org_id = t.org_id AND p.id = t.project_id"
            " WHERE t.org_id = :org AND t.due_on BETWEEN :first AND :last"
            "   AND t.deleted_at IS NULL AND s.category NOT IN ('done', 'cancelled')"
            "   AND p.deleted_at IS NULL AND p.archived_at IS NULL"
            "   AND (t.owner_id = :who OR EXISTS (SELECT FROM work.task_contributor c"
            "     WHERE c.org_id = t.org_id AND c.task_id = t.id AND c.user_id = :who))"
            " ORDER BY t.due_on, t.id LIMIT 500",
            org=org_id, who=user_id, first=first, last=last,
        )  # fmt: skip
    return [DueTask.model_validate(r, from_attributes=True) for r in rows]


class Firm(BaseModel):
    """How the projects someone may see stand together."""

    # Every project they may see, archived ones too
    ids: set[UUID]
    # Of those that go on
    projects: list[Standing]
    weeks: list[WeekOfWork]
    milestones: list[Milestone]
    turns: list[Turn]
    # How many go on that they may not see
    left_out: int


async def firm_of(
    run: Runtime,
    org: OrgContext,
    today: date,
    *,
    weeks: tuple[date, date],
    ahead: tuple[date, date],
) -> Firm:
    ids = await projects_of(run, org)
    async with work(run, org) as tx:
        counted, by_week = await firm.counts(tx, ids, today, *weeks)
        standings = await firm.standings(tx, ids, counted)
        going_on = [p.id for p in standings]
        return Firm(
            ids=ids, projects=standings,
            weeks=by_week,
            milestones=await firm.milestones(tx, going_on, *ahead),
            turns=await firm.turns(tx, going_on),
            left_out=len(await firm.going_on(tx) - ids),
        )  # fmt: skip


async def without_lead(run: Runtime, org: OrgContext) -> int:
    async with work(run, org) as tx:
        return await firm.without_lead(tx)


class Days(BaseModel):
    """The working days of the organization in some time, and who is away on them."""

    # Each with the holiday on it, if it is one
    days: dict[date, str | None]
    away: dict[UUID, set[date]]


async def days_of(
    run: Runtime, org_id: UUID, people: Collection[UUID], first: date, last: date
) -> Days:
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        calendar = await calendars.usual(tx)
        gone = await calendars.away(tx, people)
    weekdays = calendar.weekdays if calendar else range(5)
    holidays = {h.day: h.name for h in calendar.holidays} if calendar else {}
    every = (first + timedelta(days=n) for n in range((last - first).days + 1))
    days = {d: holidays.get(d) for d in every if d.weekday() in weekdays}
    return Days(
        days=days,
        away={
            who: {d for d in days if any(a <= d <= b for a, b in spans)}
            for who, spans in gone.items()
        },
    )


async def client_names(run: Runtime, org_id: UUID, ids: Collection[UUID]) -> dict[UUID, str]:
    """Those of these clients that exist. Every member may see them, guests may not."""
    if not ids:
        return {}
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT id, name FROM work.client WHERE org_id = :org AND id = ANY(:ids)",
            org=org_id, ids=list(ids),
        )  # fmt: skip
    return {r.id: r.name for r in rows}


async def project_ids(run: Runtime, org_id: UUID) -> list[UUID]:
    """All of them, also those in the trash."""
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all("SELECT id FROM work.project WHERE org_id = :org", org=org_id)
    return [r.id for r in rows]


async def approvers(run: Runtime, org_id: UUID) -> set[UUID]:
    """Everyone who leads or manages any project here, through a team or not."""
    return await _of_roles(run, org_id, ("lead", "manager"), None)


async def _of_roles(
    run: Runtime, org_id: UUID, roles: Collection[str], project_id: UUID | None
) -> set[UUID]:
    async with run.db.transaction(Module.WORK, org_id=org_id) as tx:
        rows = await tx.all(
            "SELECT DISTINCT m.principal_kind, m.principal_id FROM work.project_member m"
            " JOIN work.project p ON p.org_id = m.org_id AND p.id = m.project_id"
            " WHERE m.org_id = :org AND m.role = ANY(:roles) AND p.deleted_at IS NULL"
            "   AND (CAST(:p AS uuid) IS NULL OR p.id = :p)",
            org=org_id, roles=list(roles), p=project_id,
        )  # fmt: skip
    teams = {r.principal_id for r in rows if r.principal_kind == "team"}
    found = {r.principal_id for r in rows if r.principal_kind == "user"}
    for people in (await team_people(run, org_id, teams)).values():
        found |= people
    return found


async def about_person(run: Runtime, org_id: UUID, user_id: UUID) -> Mine:
    """For their own copy."""
    return await mine(run, Module.WORK, org_id, user_id, _MINE)


_MINE = {
    "tasks": (
        "SELECT id, project_id, number, created_at, completed_at FROM work.task"
        " WHERE org_id = :org AND owner_id = :who AND deleted_at IS NULL ORDER BY id"
    ),
    "time_off": (
        "SELECT first_on, last_on, created_at FROM work.time_off"
        " WHERE org_id = :org AND user_id = :who ORDER BY first_on"
    ),
    "saved_views": (
        "SELECT name, project_id, shared, created_at FROM work.saved_view"
        " WHERE org_id = :org AND created_by = :who ORDER BY id"
    ),
    "project_updates": (
        "SELECT project_id, at, health, reason FROM work.project_update"
        " WHERE org_id = :org AND author_id = :who ORDER BY at"
    ),
}
