from uuid import UUID

from fastapi import APIRouter
from pydantic import Field

from core.identity import teams
from core.identity.auth_api import Name
from core.identity.orgs_api import ORG, Admin, Repeatable, Version, _in
from core.identity.public import InOrg
from core.identity.teams import Team
from core.kit.api import Body, conflict
from core.kit.runtime import Run

router = APIRouter(tags=["organization"])


class TeamBody(Body):
    name: Name = Field(max_length=100)
    lead_id: UUID | None = None
    member_ids: set[UUID] = Field(default=set(), max_length=500)


class TeamChange(Body):
    name: Name = Field(default="", max_length=100)
    lead_id: UUID | None = None
    member_ids: set[UUID] = Field(default=set(), max_length=500)


@router.get(f"{ORG}/teams", operation_id="listTeams")
async def list_teams(org: InOrg, run: Run) -> list[Team]:
    await run.authz.require_read(org.user_id, "can_list_people", f"organization:{org.org_id}")
    async with _in(run, org) as tx:
        return await teams.every(tx)


@router.post(f"{ORG}/teams", status_code=201, operation_id="createTeam")
async def create_team(body: TeamBody, org: Admin, run: Run, once: Repeatable) -> Team:
    async with _in(run, org) as tx:
        return await once.run(
            tx, body, Team,
            lambda: teams.create(tx, run.authz, body.name, body.lead_id, body.member_ids),
        )  # fmt: skip


@router.patch(f"{ORG}/teams/{{team_id}}", operation_id="changeTeam")
async def change_team(
    team_id: UUID, body: TeamChange, org: Admin, version: Version, run: Run
) -> Team:
    """Send only what changes. `member_ids` is the whole team as it should be."""
    async with _in(run, org) as tx:
        now = await teams.get(tx, team_id)
        sent = body.model_fields_set
        after = await teams.change(
            tx, run.authz, team_id, version,
            body.name if "name" in sent else now.name,
            body.lead_id if "lead_id" in sent else now.lead_id,
            body.member_ids if "member_ids" in sent else set(now.member_ids),
        )  # fmt: skip
        if after is None:
            now = await teams.get(tx, team_id)
            raise conflict(now, now.version)
        return after


@router.delete(f"{ORG}/teams/{{team_id}}", status_code=204, operation_id="removeTeam")
async def remove_team(team_id: UUID, org: Admin, run: Run) -> None:
    """Its people lose what the team gave them on projects, unless they are there themselves."""
    async with _in(run, org) as tx:
        await teams.remove(tx, run.authz, team_id)
