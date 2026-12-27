import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import Field, StringConstraints

from core.identity.public import InOrg, OrgContext, members_by_email
from core.kit.api import Body
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime
from core.work import imports, members
from core.work.base import MANY_AT_ONCE, Repeatable, work
from core.work.cells import Order
from core.work.imports import Column, ImportedTasks, Known, Place, Preview, Sheet, Wanted
from core.work.projects import ProjectDetail
from core.work.projects_api import may_create_projects

router = APIRouter()

type Text = Annotated[str, StringConstraints(max_length=200)]


class ImportFile(Body):
    """Tasks as CSV, with the names of its columns in the first row. Leave out what should be
    guessed: the reply to a check says what was made of it."""

    csv: str = Field(min_length=1, max_length=5_000_000)
    columns: list[Column] | None = Field(default=None, max_length=imports.MOST_COLUMNS)
    project_id: UUID | None = Field(default=None, description="For rows that name no project")
    dates: Order | None = None
    usual_dates: Order = Field(
        default="day_first", description="For dates that could be read both ways"
    )
    statuses: dict[Text, Text] = Field(
        default={}, max_length=500, description="Words in the file, and the status each stands for"
    )
    leave_people_out: bool = Field(
        default=False, description="Import tasks without people who are not on the project"
    )

    @property
    def wanted(self) -> Wanted:
        return Wanted(
            self.columns,
            self.project_id,
            self.dates,
            self.usual_dates,
            self.statuses,
            self.leave_people_out,
        )


class Import(ImportFile):
    plan: str = Field(description="From the check, so that what is saved is what it showed")


class _Rights(dict[UUID, tuple[bool, bool, set[UUID]]]):
    """For each project they may see: whether they may add tasks, give them to others, and to
    whom."""


async def _rights(run: Runtime, org: OrgContext, sheet: Sheet, wanted: Wanted) -> _Rights:
    async with work(run, org) as tx:
        found = await imports.matching(tx, imports.project_words(sheet, wanted), wanted.project_id)
    seen = await run.authz.which(
        org.user_id, "can_view_internal", [f"project:{p}" for p in found]
    )  # fmt: skip
    there = [p for p in found if f"project:{p}" in seen]
    if wanted.project_id and wanted.project_id not in there:
        raise not_found()
    if len(there) > 2 * imports.MOST_PROJECTS:
        raise Problem(
            422, "csv_projects", f"A file goes to at most {imports.MOST_PROJECTS} projects"
        )
    out = _Rights()
    for p in there:
        adds, leads = await asyncio.gather(
            run.authz.allowed(org.user_id, "can_create_task", f"project:{p}", change=True),
            run.authz.allowed(org.user_id, "can_edit_any_task", f"project:{p}", change=True),
        )
        out[p] = adds, leads, set(await members.staff_of(run, org.org_id, p)) if adds else set()
    return out


async def _may_create(run: Runtime, org: OrgContext) -> bool:
    try:
        await may_create_projects(org, run)
    except Problem:
        return False
    return True


@router.post("/imports/check", operation_id="checkImport", dependencies=MANY_AT_ONCE)
async def check_import(body: ImportFile, org: InOrg, run: Run) -> Preview:
    """Says what importing the file would do, and everything to put right first. Saves nothing."""
    return (await _look(run, org, body)).preview


async def _look(run: Runtime, org: OrgContext, body: ImportFile) -> imports.Plan:
    sheet, rights, people, may = await _known(run, org, body)
    async with work(run, org) as tx:
        found = await imports.details(tx, rights, holding=False)
        taken = await imports.codes(tx)
    known = _together(org, rights, found, people, may, taken)
    return await asyncio.to_thread(imports.plan, sheet, body.wanted, known)


async def _known(
    run: Runtime, org: OrgContext, body: ImportFile
) -> tuple[Sheet, _Rights, dict[str, UUID], bool]:
    sheet = await asyncio.to_thread(imports.read, body.csv)
    may = await _may_create(run, org)
    rights = await _rights(run, org, sheet, body.wanted)
    if not may and not any(adds for adds, _, _ in rights.values()):
        raise Problem(403, "not_allowed", "Your role does not allow this")
    words = await asyncio.to_thread(imports.people_words, sheet)
    people = await members_by_email(run, org.org_id, words)
    return sheet, rights, people, may


def _together(
    org: OrgContext, rights: _Rights, found: dict[UUID, ProjectDetail],
    people: dict[str, UUID], may: bool, taken: set[str],
) -> Known:  # fmt: skip
    places = {i: Place(found[i], *r) for i, r in rights.items() if i in found}
    return Known(org.user_id, places, may, people, taken)


@router.post("/imports", status_code=201, operation_id="importTasks", dependencies=MANY_AT_ONCE)
async def import_tasks(body: Import, org: InOrg, run: Run, once: Repeatable) -> ImportedTasks:
    """All of it or nothing. Refuses when anything changed since the check."""
    sheet, rights, people, may = await _known(run, org, body)
    async with work(run, org) as tx:

        async def save() -> ImportedTasks:
            found = await imports.details(tx, rights, holding=True)
            known = _together(org, rights, found, people, may, await imports.codes(tx))
            plan = await asyncio.to_thread(imports.plan, sheet, body.wanted, known)
            if plan.preview.plan is None or plan.preview.plan != body.plan:
                raise Problem(
                    409, "changed_since_check",
                    "Something changed since the preview, so nothing was saved. Look again",
                )  # fmt: skip
            return await imports.save(tx, run.authz, plan.targets)

        return await once.run(tx, body, ImportedTasks, save)
