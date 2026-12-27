"""Asking clients for approval, and their answer."""

from datetime import date
from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter
from pydantic import Field, StringConstraints, model_validator

from core.collaboration import approvals
from core.collaboration.approvals import Approval, Decision, Round
from core.collaboration.base import Matter, Repeatable, talk
from core.collaboration.following import still_stands
from core.collaboration.happenings import Standing
from core.file.public import share_version
from core.identity.public import InOrg, OrgContext, names
from core.kit.api import Body, Limit, Page, decode_cursor, encode_cursor
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime
from core.work.public import has_clients, project_facts, share_milestone

router = APIRouter()

Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class NewApproval(Body):
    """A milestone, or exactly one version of a file."""

    task_id: UUID | None = None
    file_id: UUID | None = None
    file_version: int | None = Field(default=None, ge=1)
    note: Words | None = Field(default=None, description="For the client to read")
    wanted_by: date | None = None

    @model_validator(mode="after")
    def _one_thing(self) -> Self:
        if (self.task_id is None) == (self.file_id is None):
            raise ValueError("send either task_id or file_id")
        if (self.file_id is None) != (self.file_version is None):
            raise ValueError("send file_version with file_id, and only then")
        return self


class Answer(Body):
    round: int = Field(ge=1, description="The one they looked at. A newer one is not decided by it")
    decision: Decision
    reason: Words | None = None

    @model_validator(mode="after")
    def _why(self) -> Self:
        if self.decision == "changes_requested" and self.reason is None:
            raise ValueError("say what should change")
        return self


class RoundView(Round):
    asker: str


class ApprovalView(Approval):
    rounds: list[RoundView]  # type: ignore[assignment]
    state: Standing | None


async def views(run: Runtime, org: OrgContext, found: list[Approval]) -> list[ApprovalView]:
    people = await names(run, org.org_id, {r.asked_by for a in found for r in a.rounds})
    return [
        ApprovalView(
            id=a.id, project_id=a.project_id, about=a.about, about_id=a.about_id, state=a.standing,
            rounds=[
                RoundView(**r.model_dump(), asker=people.get(r.asked_by, "")) for r in a.rounds
            ],
        )
        for a in found
    ]  # fmt: skip


async def _open_project(run: Runtime, org: OrgContext, project_id: UUID) -> None:
    project = (await project_facts(run, org.org_id, [project_id])).get(project_id)
    if project is None:
        raise not_found()
    if project.archived:
        raise Problem(409, "project_archived", "This project is archived, so it cannot be changed")


async def _may_ask(run: Runtime, org: OrgContext, project_id: UUID) -> None:
    await run.authz.require_change(
        org.user_id, "can_share_with_client", f"project:{project_id}", visible="can_view_internal"
    )
    await _open_project(run, org, project_id)


@router.get("/projects/{project_id}/approvals", operation_id="listApprovals")
async def list_approvals(
    project_id: UUID, org: InOrg, run: Run, limit: Limit = 50, cursor: str | None = None
) -> Page[ApprovalView]:
    """What was asked here, with every round. The newest first."""
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    if project_id not in await project_facts(run, org.org_id, [project_id]):
        raise not_found()
    before = decode_cursor(cursor, [UUID])[0] if cursor else None
    async with talk(run, org) as tx:
        found = await approvals.of_project(tx, project_id, limit + 1, before)
    page = found[:limit]
    return Page(
        items=await views(run, org, page),
        next_cursor=encode_cursor(page[-1].id) if len(found) > limit else None,
    )


@router.post("/approvals", status_code=201, operation_id="askForApproval")
async def ask_for_approval(
    body: NewApproval, org: InOrg, run: Run, repeat: Repeatable
) -> ApprovalView:
    """Shares it with the clients too. While they have not decided, nobody can ask again."""

    matter: Matter = "task" if body.task_id else "file"
    about_id = body.task_id or body.file_id
    assert about_id  # noqa: S101

    async def allowed(project_id: UUID) -> None:
        await _may_ask(run, org, project_id)
        if not await has_clients(run, org.org_id, project_id):
            raise Problem(409, "no_clients", "Invite a client to this project first")
        # Before anything is shared for a question that cannot be asked
        async with talk(run, org) as tx:
            earlier = await approvals.about(tx, matter, about_id)
        waiting = next((a.open for a in earlier if a.project_id == project_id), None)
        if waiting and waiting.file_version != body.file_version:
            raise approvals.still_open()

    if body.task_id:
        task = await share_milestone(run, org, body.task_id, allowed)
        project_id, title, due_on = task.project_id, task.title, task.due_on
    else:
        assert body.file_id and body.file_version  # noqa: S101, PT018
        file = await share_version(run, org, body.file_id, body.file_version, allowed)
        project_id, title, due_on = file.project_id, file.name, None

    async def ask() -> Approval:
        return await approvals.ask(
            tx, project_id=project_id, matter=matter, about_id=about_id,
            title=title, due_on=due_on, file_version=body.file_version, note=body.note,
            wanted_by=body.wanted_by,
        )  # fmt: skip

    async with talk(run, org) as tx:
        made = await repeat.run(tx, body, Approval, ask)
    if made.open and not await still_stands(run, org.org_id, made):
        # Someone took it back from the clients, or changed it, while this was asked
        async with talk(run, org) as tx:
            now = await approvals.find(tx, made.id, lock=True)
            if now and now.open:
                await approvals.withdraw(tx, made.id)
        raise Problem(409, "changed_meanwhile", "Someone changed this just now. Look at it again")
    return (await views(run, org, [made]))[0]


async def _one(run: Runtime, org: OrgContext, approval_id: UUID) -> Approval:
    async with talk(run, org) as tx:
        found = await approvals.find(tx, approval_id)
    if found is None:
        raise not_found()
    return found


@router.post("/approvals/{approval_id}/withdraw", operation_id="withdrawApproval")
async def withdraw_approval(approval_id: UUID, org: InOrg, run: Run) -> ApprovalView:
    """Before the client decided. The round stays on record."""
    found = await _one(run, org, approval_id)
    await _may_ask(run, org, found.project_id)
    name = (await names(run, org.org_id, {org.user_id})).get(org.user_id)
    async with talk(run, org) as tx:
        made = await approvals.withdraw(tx, approval_id, name)
    return (await views(run, org, [made]))[0]


async def decide(run: Runtime, org: OrgContext, approval_id: UUID, body: Answer) -> Approval:
    """Only by a client of the project, in their own name."""
    found = await _one(run, org, approval_id)
    await run.authz.require_change(
        org.user_id, "can_approve_deliverable", f"project:{found.project_id}", visible="can_view"
    )
    await _open_project(run, org, found.project_id)
    now = found.open
    if now and now.number == body.round and not await still_stands(run, org.org_id, found):
        raise Problem(409, "not_shared", "The team has changed this, or no longer shares it")
    name = (await names(run, org.org_id, {org.user_id}))[org.user_id]
    async with talk(run, org) as tx:
        return await approvals.decide(tx, approval_id, body.round, body.decision, body.reason, name)
