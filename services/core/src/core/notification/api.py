"""A person's own notices, and how they want to hear of things. Nobody sees another's."""

from datetime import datetime, time
from typing import Annotated, Self
from uuid import UUID
from zoneinfo import available_timezones

from fastapi import APIRouter, Depends, Response
from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, model_validator

from core.identity.public import InOrg, OrgContext
from core.kit.api import Body, Limit, Page, conflict, decode_cursor, encode_cursor, etag, if_match
from core.kit.db import Module
from core.kit.errors import Problem
from core.kit.runtime import Run, Runtime
from core.notification import choices, notices
from core.notification.choices import Kinds, Preferences, Stale, Ways
from core.notification.showing import NoticeView, views, visible
from core.notification.timing import Clock
from core.work.public import project_facts

router = APIRouter(prefix="/v1/orgs/{org_id}", tags=["notifications"])

Version = Annotated[int, Depends(if_match)]
# A badge says no more than "99+"
MOST_COUNTED = 100
_ZONES = available_timezones()


def _known(zone: str) -> str:
    if zone not in _ZONES:
        raise ValueError("not a known time zone")
    return zone


def _on_the_minute(at: time) -> time:
    if at.tzinfo or at.second or at.microsecond:
        raise ValueError("send hours and minutes")
    return at


Zone = Annotated[str, Field(max_length=60), AfterValidator(_known)]
At = Annotated[time, AfterValidator(_on_the_minute)]


class UnreadCount(BaseModel):
    # Counted up to 100
    count: int


class ReadNotices(Body):
    """Some of them, those about one thing, or all up to a moment."""

    ids: Annotated[list[UUID], Field(max_length=200)] | None = None
    about_id: UUID | None = None
    until: AwareDatetime | None = None

    @model_validator(mode="after")
    def _one(self) -> Self:
        if sum(x is not None for x in (self.ids, self.about_id, self.until)) != 1:
            raise ValueError("send one of ids, about_id and until")
        return self


class ProjectChoice(BaseModel):
    project_id: UUID
    name: str
    code: str
    kinds: Kinds


class PreferencesView(Preferences):
    # Only those that differ
    projects: list[ProjectChoice]


class WaysChange(Body):
    app: bool
    email: bool
    push: bool | None = Field(default=None, description="Without it, that stays as it is")


class KindsChange(Body):
    assigned: WaysChange | None = None
    mentioned: WaysChange | None = None
    commented: WaysChange | None = None
    approval: WaysChange | None = None
    client: WaysChange | None = None
    due: WaysChange | None = None
    status: WaysChange | None = None
    budget: WaysChange | None = None

    def over(self, now: Kinds) -> Kinds:
        sent = self.model_dump(exclude_none=True)
        return {k: Ways.model_validate(w.model_dump() | sent.get(k, {})) for k, w in now.items()}


class PreferencesChange(Body):
    zone: Zone | None = None
    # Both or neither. Null for none
    quiet_from: At | None = None
    quiet_to: At | None = None
    digest_at: At | None = None
    kinds: KindsChange | None = None

    @model_validator(mode="after")
    def _both(self) -> Self:
        sent = self.model_fields_set
        if ("quiet_from" in sent) != ("quiet_to" in sent) or (
            (self.quiet_from is None) != (self.quiet_to is None)
        ):
            raise ValueError("send quiet_from and quiet_to together")
        if self.quiet_from is not None and self.quiet_from == self.quiet_to:
            raise ValueError("quiet hours need a beginning and an end")
        return self


@router.get("/notifications", operation_id="listNotifications")
async def list_notifications(
    org: InOrg, run: Run, unread: bool = False, limit: Limit = 50, cursor: str | None = None
) -> Page[NoticeView]:
    """What happened that concerns them, the newest first. Kept for 90 days."""
    keys = decode_cursor(cursor, [datetime.fromisoformat, UUID]) if cursor else None
    async with run.db.transaction(Module.NOTIFICATION, org_id=org.org_id) as tx:
        projects = await notices.projects(tx, org.user_id, unread=unread)
    may = await _open(run, org, projects)
    async with run.db.transaction(Module.NOTIFICATION, org_id=org.org_id) as tx:
        found = await notices.page(
            tx, org.user_id, may, unread=unread, limit=limit + 1,
            before=(keys[0], keys[1]) if keys else None,
        )  # fmt: skip
    page = found[:limit]
    return Page(
        items=await views(run, org.org_id, org.user_id, page),
        next_cursor=encode_cursor(page[-1].last_at, page[-1].id) if len(found) > limit else None,
    )


async def _open(run: Runtime, org: OrgContext, projects: list[UUID]) -> set[UUID]:
    """Those that are there and may be seen, from inside or as their client."""
    seen = await visible(run, org.user_id, projects)
    return set(await project_facts(run, org.org_id, seen.inside | seen.portal))


@router.get("/notifications/unread-count", operation_id="countUnreadNotifications")
async def count_unread_notifications(org: InOrg, run: Run) -> UnreadCount:
    async with run.db.transaction(Module.NOTIFICATION, org_id=org.org_id) as tx:
        projects = await notices.projects(tx, org.user_id, unread=True)
    may = await _open(run, org, projects)
    if not may:
        return UnreadCount(count=0)
    async with run.db.transaction(Module.NOTIFICATION, org_id=org.org_id) as tx:
        return UnreadCount(count=await notices.unread_count(tx, org.user_id, may, MOST_COUNTED))


@router.post("/notifications/read", status_code=204, operation_id="readNotifications")
async def read_notifications(body: ReadNotices, org: InOrg, run: Run) -> None:
    async with run.db.transaction(
        Module.NOTIFICATION, org_id=org.org_id, user_id=org.user_id
    ) as tx:
        await notices.read(
            tx, org.user_id, ids=body.ids or (), about_id=body.about_id, until=body.until
        )


@router.get("/notification-preferences", operation_id="getNotificationPreferences")
async def get_notification_preferences(
    org: InOrg, run: Run, response: Response
) -> PreferencesView:  # fmt: skip
    async with run.db.transaction(Module.NOTIFICATION, org_id=org.org_id) as tx:
        now = await choices.preferences(tx, org.user_id, client=org.role == "guest")
    response.headers["ETag"] = etag(now.version)
    return await _view(run, org, now)


async def _view(run: Runtime, org: OrgContext, now: Preferences) -> PreferencesView:
    async with run.db.transaction(Module.NOTIFICATION, org_id=org.org_id) as tx:
        own = await choices.of_projects(tx, org.user_id)
    projects = await project_facts(run, org.org_id, (await visible(run, org.user_id, own)).inside)
    return PreferencesView(
        **now.model_dump(),
        projects=sorted(
            (
                ProjectChoice(project_id=p.id, name=p.name, code=p.code, kinds=own[p.id])
                for p in projects.values()
            ),
            key=lambda c: (c.name.lower(), c.project_id),
        ),
    )


@router.patch("/notification-preferences", operation_id="changeNotificationPreferences")
async def change_notification_preferences(
    body: PreferencesChange, org: InOrg, run: Run, version: Version, response: Response
) -> PreferencesView:
    """What waits to be emailed follows the new times too."""
    async with run.db.transaction(Module.NOTIFICATION, org_id=org.org_id) as tx:
        now = await choices.preferences(tx, org.user_id, client=org.role == "guest")
    if now.version != version:
        raise conflict(await _view(run, org, now), now.version)
    clock = {f: getattr(now, f) for f in Clock.model_fields} | {
        f: getattr(body, f)
        for f in body.model_fields_set & Clock.model_fields.keys()
        if f != "zone" or body.zone
    }
    try:
        async with run.db.transaction(
            Module.NOTIFICATION, org_id=org.org_id, user_id=org.user_id
        ) as tx:
            saved = await choices.save(
                tx, org.user_id, version, Clock.model_validate(clock),
                body.kinds.over(now.kinds) if body.kinds else now.kinds,
            )  # fmt: skip
    except Stale as e:
        raise conflict(await _view(run, org, e.current), e.current.version) from e
    response.headers["ETag"] = etag(saved.version)
    return await _view(run, org, saved)


@router.put("/notification-preferences/projects/{project_id}", operation_id="chooseForProject")
async def choose_for_project(
    project_id: UUID, body: KindsChange, org: InOrg, run: Run
) -> PreferencesView:
    """What is not sent stays as it is for all projects now."""
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    async with run.db.transaction(
        Module.NOTIFICATION, org_id=org.org_id, user_id=org.user_id
    ) as tx:
        now = await choices.preferences(tx, org.user_id)
        own = await choices.of_projects(tx, org.user_id)
        if project_id not in own and len(own) >= choices.MOST_PROJECTS:
            raise Problem(
                409, "too_many_choices",
                f"At most {choices.MOST_PROJECTS} projects can have choices of their own",
            )  # fmt: skip
        await choices.choose(tx, org.user_id, project_id, body.over(now.kinds))
    return await _view(run, org, now)


@router.delete(
    "/notification-preferences/projects/{project_id}", status_code=204,
    operation_id="chooseAsUsual",
)  # fmt: skip
async def choose_as_usual(project_id: UUID, org: InOrg, run: Run) -> None:
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    async with run.db.transaction(
        Module.NOTIFICATION, org_id=org.org_id, user_id=org.user_id
    ) as tx:
        await choices.as_usual(tx, org.user_id, project_id)
