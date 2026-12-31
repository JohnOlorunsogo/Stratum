"""AI in an organization. Only people come in here, never a program with an API key."""

from contextlib import AbstractAsyncContextManager
from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import AfterValidator, BaseModel, Field

from core.ai import connections, proposals, runs, setting, usage
from core.ai.connections import Connection, NewConnection
from core.ai.gate import WithAi, open_here
from core.ai.offer import FEATURES
from core.ai.proposals import Proposal, ProposalSource, WhyRefused
from core.ai.runs import Run as AiRun
from core.ai.setting import Setting
from core.ai.usage import Usage
from core.identity.public import InOrg, OrgContext, Recently, Session
from core.kit.api import Body, Idempotency, conflict, etag, if_match
from core.kit.db import Module, Tx
from core.kit.errors import Problem, not_found
from core.kit.limits import Rule
from core.kit.runtime import Run, Runtime

router = APIRouter(prefix="/v1/orgs/{org_id}/ai", tags=["ai"])
Version = Annotated[int, Depends(if_match)]
Repeatable = Annotated[Idempotency, Depends()]
# Each may cost the organization money
ASKING = Rule("ai-runs", 60, 3600)


class AiSetting(Setting):
    # Operators have not opened AI to this organization, or stopped it. Screens then say nothing
    stopped: bool
    in_plan: bool
    # Always sent, so clients need not know what they are without
    on: bool
    monthly_limit: int
    version: int


class AiSettingChange(Body):
    """What is left out stays."""

    on: bool | None = None
    monthly_limit: int | None = Field(default=None, ge=0, le=10**12, description="In tokens")


def _ai(run: Runtime, org: OrgContext) -> AbstractAsyncContextManager[Tx]:
    return run.db.transaction(Module.AI, org_id=org.org_id, user_id=org.user_id)


async def _may_change(run: Runtime, org: OrgContext) -> None:
    await run.authz.require_change(
        org.user_id, "can_administer", f"organization:{org.org_id}", visible="can_administer"
    )
    _administers(org)


async def _may_look(run: Runtime, org: OrgContext) -> None:
    await run.authz.require_read(org.user_id, "can_administer", f"organization:{org.org_id}")
    _administers(org)


def _administers(org: OrgContext) -> None:
    # The permission engine may lag a moment behind a lost role. The database does not
    if org.role not in ("owner", "administrator"):
        raise not_found()


async def _view(tx: Tx, org: OrgContext, now: Setting, response: Response) -> AiSetting:
    response.headers["ETag"] = etag(now.version)
    s = org.standing
    return AiSetting(
        **now.model_dump(), stopped=not await open_here(tx), in_plan=s.has("ai") and not s.over
    )


@router.get("/setting", operation_id="getAiSetting")
async def get_setting(org: InOrg, _: Session, run: Run, response: Response) -> AiSetting:
    await _may_look(run, org)
    async with _ai(run, org) as tx:
        return await _view(tx, org, await setting.read(tx), response)


@router.patch("/setting", operation_id="changeAiSetting")
async def change_setting(
    body: AiSettingChange, org: InOrg, _: Recently, run: Run, version: Version, response: Response
) -> AiSetting:
    """Switches all of AI on or off, for everyone, or sets its monthly limit. Off always works,
    also after the plan ended. It ends open proposals too. What is under way when the limit is
    reached ends then."""
    await _may_change(run, org)
    async with _ai(run, org) as tx:
        if body.on:
            if not await open_here(tx):
                raise Problem(409, "ai_stopped", "AI is not open to this organization")
            org.standing.still_runs()
            org.standing.need("ai")
        after = await setting.change(tx, version, on=body.on, monthly_limit=body.monthly_limit)
        if after is None:
            now = await setting.read(tx)
            raise conflict(now, now.version)
        return await _view(tx, org, after, response)


# --- the models it connected ----------------------------------------------------


class Connections(BaseModel):
    items: list[Connection]
    # The names of the boxes on the server's own network that this organization may connect
    boxes: list[str]


@router.get("/connections", operation_id="listAiConnections")
async def list_connections(org: InOrg, _: Session, run: Run) -> Connections:
    """Also while AI is off: it says who still has a key here."""
    await _may_look(run, org)
    async with _ai(run, org) as tx:
        return Connections(
            items=await connections.listed(tx),
            boxes=[b.name for b in connections.boxes(org.org_id)],
        )


@router.post("/connections", status_code=201, operation_id="addAiConnection")
async def add_connection(
    body: NewConnection, org: WithAi, _: Recently, run: Run, once: Repeatable
) -> Connection:
    """The key is never shown again. To change anything, add another and remove this one."""
    await _may_change(run, org)
    address = None if body.box else await connections.address_of(body)
    async with _ai(run, org) as tx:
        return await once.run(tx, body, Connection, lambda: connections.add(tx, body, address))


@router.delete("/connections/{connection_id}", status_code=204, operation_id="removeAiConnection")
async def remove_connection(connection_id: UUID, org: InOrg, _: Recently, run: Run) -> None:
    """The key is gone at once. Works also while AI is off, stopped, or the plan has ended."""
    await _may_change(run, org)
    async with _ai(run, org) as tx:
        await connections.remove(tx, connection_id)


@router.post("/connections/{connection_id}/test", status_code=202, operation_id="testAiConnection")
async def try_connection(connection_id: UUID, org: WithAi, _: Session, run: Run) -> Connection:
    """Tries out what the model can do, which takes some minutes and costs tokens. It is done by
    itself when a model is added, and each night. Asking again while one waits changes nothing."""
    await _may_change(run, org)
    async with _ai(run, org) as tx:
        return await connections.try_again(tx, connection_id)


@router.post("/connections/{connection_id}/use", operation_id="useAiConnection")
async def use_connection(connection_id: UUID, org: WithAi, _: Recently, run: Run) -> Connection:
    """From now on this model does the work, and the one before it no longer."""
    await _may_change(run, org)
    async with _ai(run, org) as tx:
        return await connections.use(tx, connection_id)


# --- what it used, and what it kept ---------------------------------------------


@router.get("/usage", operation_id="getAiUsage")
async def get_usage(org: InOrg, _: Session, run: Run) -> Usage:
    """In tokens, by month and feature. Never by person."""
    await _may_look(run, org)
    async with _ai(run, org) as tx:
        return await usage.of_months(tx, (await setting.read(tx)).monthly_limit)


@router.delete("/records", status_code=204, operation_id="deleteAiRecords")
async def delete_records(org: InOrg, _: Recently, run: Run) -> None:
    """All that was asked, read, written and proposed. What is under way ends. The counts of
    tokens stay."""
    await _may_change(run, org)
    async with _ai(run, org) as tx:
        await runs.forget_all(tx)


# --- asking ---------------------------------------------------------------------


def _now(day: date | None) -> date | None:
    # Somewhere it is already tomorrow, and somewhere still yesterday
    if day and abs(day - datetime.now(UTC).date()) > timedelta(days=1):
        raise ValueError("must be today")
    return day


class NewRun(Body):
    feature: str = Field(max_length=50)
    project_id: UUID
    today: Annotated[date | None, AfterValidator(_now)] = Field(
        default=None, description="The day it is where the person is. Left out: by UTC"
    )


@router.post("/runs", status_code=202, operation_id="askAi")
async def ask_ai(body: NewRun, org: WithAi, _: Session, run: Run, once: Repeatable) -> AiRun:
    """Begins within seconds and may take two minutes. While one for the same is under way, that
    one comes back."""
    feature = FEATURES.get(body.feature)
    if feature is None:
        raise Problem(422, "ai_no_such_feature", "AI cannot do this")
    await feature.may(run, org, body.project_id)
    await run.limits.hit(ASKING, str(org.user_id))
    today = body.today or datetime.now(UTC).date()
    async with _ai(run, org) as tx:
        return await once.run(
            tx, body, AiRun, lambda: runs.ask_for(tx, feature, body.project_id, today)
        )


@router.get("/runs", operation_id="listAiRuns")
async def list_runs(project_id: UUID, org: WithAi, _: Session, run: Run) -> list[AiRun]:
    """What they asked for in this project and have not settled yet: under way, or with a proposal
    that is still open. So a screen that was closed finds it again."""
    await run.authz.require_read(org.user_id, "can_view_internal", f"project:{project_id}")
    async with _ai(run, org) as tx:
        return await runs.unsettled(tx, project_id)


@router.get("/runs/{run_id}", operation_id="getAiRun")
async def get_run(run_id: UUID, org: InOrg, _: Session, run: Run) -> AiRun:
    """Only of who asked. Also while AI is off: it says that it ended because of that."""
    async with _ai(run, org) as tx:
        return await runs.one(tx, run_id)


@router.get("/runs/{run_id}/facts", operation_id="listAiRunFacts")
async def list_run_facts(run_id: UUID, org: WithAi, _: Session, run: Run) -> list[ProposalSource]:
    """What it gathered, for when no good draft came of it. Only of who asked, and without what they
    may no longer see."""
    return await proposals.gathered(run, org, run_id)


@router.post("/runs/{run_id}/stop", operation_id="stopAiRun")
async def stop_run(run_id: UUID, org: InOrg, _: Session, run: Run) -> AiRun:
    async with _ai(run, org) as tx:
        return await runs.stop(tx, run_id)


# --- what it proposes -----------------------------------------------------------


@router.get("/proposals/{proposal_id}", operation_id="getAiProposal")
async def get_proposal(proposal_id: UUID, org: WithAi, _: Session, run: Run) -> Proposal:
    """Only of who asked. What they may no longer see is left out."""
    return await proposals.opened(run, org, proposal_id)


@router.post("/proposals/{proposal_id}/take", operation_id="takeAiProposal")
async def take_proposal(proposal_id: UUID, org: WithAi, _: Session, run: Run) -> Proposal:
    """Gives the text to work with, and changes nothing else. Again gives it again."""
    seen = await proposals.opened(run, org, proposal_id)
    async with _ai(run, org) as tx:
        at = await proposals.settle(tx, proposal_id, "taken")
    return seen.model_copy(update={"state": "taken", "settled_at": at})


class Refusal(Body):
    reason: WhyRefused | None = None


@router.post("/proposals/{proposal_id}/refuse", status_code=204, operation_id="refuseAiProposal")
async def refuse_proposal(
    proposal_id: UUID, body: Refusal, org: WithAi, _: Session, run: Run
) -> None:
    """Only the reason is ever counted, never what the draft said. Again changes nothing."""
    async with _ai(run, org) as tx:
        await proposals.settle(tx, proposal_id, "refused", body.reason)
