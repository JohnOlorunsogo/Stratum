"""Job roles, rate cards, budgets and expenses."""

from collections.abc import Sequence
from datetime import date
from typing import Annotated, Literal, Self
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator

from core.file.public import drop_receipt, receipts
from core.identity.public import InOrg, OrgContext, names, roles_of
from core.kit.api import Body, Limit, Page, conflict, decode_cursor, encode_cursor, etag
from core.kit.errors import Problem, not_found
from core.kit.runtime import Run, Runtime
from core.time_budget import budgets, expenses, rates
from core.time_budget.base import (
    EARLIEST,
    Repeatable,
    Stale,
    Version,
    Worked,
    a_project,
    books,
    not_archived,
    open_project,
    require,
)
from core.time_budget.budgets import Budget, Use
from core.time_budget.expenses import Expense
from core.time_budget.rates import JobRole, Kind, PersonRole, Rate, RateCard
from core.work.public import approvers, client_names, project_people

router = APIRouter()

Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$", description="ISO 4217, such as EUR")]
RoleName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


def _start(day: date) -> date:
    if not EARLIEST <= day <= date(2100, 1, 1):
        raise ValueError("must be between 2000 and 2100")
    return day


Start = Annotated[date, AfterValidator(_start)]


async def _administers(run: Runtime, org: OrgContext) -> None:
    await run.authz.require_change(
        org.user_id, "can_administer", f"organization:{org.org_id}", visible="can_list_people"
    )


# --- job roles --------------------------------------------------------------


class JobRoleName(Body):
    name: RoleName


class JobRoles(BaseModel):
    roles: list[JobRole]
    # Who holds which since when. Empty for those who may not change it
    people: list[PersonRole]


class RoleSince(Body):
    role_id: UUID
    valid_from: Start


class RolesHeld(Body):
    """Every job role the person had and has, each from the day it began."""

    roles: list[RoleSince] = Field(max_length=100)

    @model_validator(mode="after")
    def _one_a_day(self) -> Self:
        if len({r.valid_from for r in self.roles}) != len(self.roles):
            raise ValueError("only one job role can begin on one day")
        return self


class PersonRoles(BaseModel):
    roles: list[PersonRole]


@router.get("/job-roles", operation_id="listJobRoles")
async def list_job_roles(org: InOrg, run: Run) -> JobRoles:
    await run.authz.require_read(org.user_id, "can_list_people", f"organization:{org.org_id}")
    async with books(run, org) as tx:
        found = await rates.roles(tx)
        people = await rates.person_roles(tx) if org.role in ("owner", "administrator") else []
    return JobRoles(roles=found, people=people)


@router.post("/job-roles", status_code=201, operation_id="createJobRole")
async def create_job_role(body: JobRoleName, org: InOrg, run: Run, repeat: Repeatable) -> JobRole:
    await _administers(run, org)
    async with books(run, org) as tx:
        return await repeat.run(tx, body, JobRole, lambda: rates.add_role(tx, body.name))


@router.put("/job-roles/{role_id}", operation_id="renameJobRole")
async def rename_job_role(
    role_id: UUID, body: JobRoleName, org: InOrg, run: Run, version: Version
) -> JobRole:
    await _administers(run, org)
    try:
        async with books(run, org) as tx:
            return await rates.rename_role(tx, role_id, version, body.name)
    except Stale as e:
        raise conflict(e.current, e.version) from e


@router.delete("/job-roles/{role_id}", status_code=204, operation_id="removeJobRole")
async def remove_job_role(role_id: UUID, org: InOrg, run: Run) -> None:
    await _administers(run, org)
    async with books(run, org) as tx:
        await rates.remove_role(tx, role_id)


@router.put("/members/{user_id}/job-roles", operation_id="setJobRoles")
async def set_job_roles(user_id: UUID, body: RolesHeld, org: InOrg, run: Run) -> PersonRoles:
    await _administers(run, org)
    if user_id not in await roles_of(run, org.org_id, [user_id]):
        raise not_found()
    async with books(run, org) as tx:
        held = await rates.put_person_roles(
            tx, user_id, [(r.role_id, r.valid_from) for r in body.roles]
        )
    return PersonRoles(roles=held)


# --- rate cards -------------------------------------------------------------


class NewRate(Body):
    """For a person, for a job role, or without either for everyone else."""

    user_id: UUID | None = None
    role_id: UUID | None = None
    amount_minor: int = Field(ge=0, le=10**9, description="For one hour")
    valid_from: Start

    @model_validator(mode="after")
    def _one_subject(self) -> Self:
        if self.user_id and self.role_id:
            raise ValueError("a rate is for a person or for a job role, not both")
        return self


Rates = Annotated[list[NewRate], Field(max_length=1000)]


class NewRateCard(Body):
    """For a client, for a project, or without either for everything else in its currency."""

    client_id: UUID | None = None
    project_id: UUID | None = None
    currency: Currency
    rates: Rates

    @model_validator(mode="after")
    def _one_subject(self) -> Self:
        if self.client_id and self.project_id:
            raise ValueError("a rate card is for a client or for a project, not both")
        return self


class RateCardChange(Body):
    """The whole list as it should be. Approved time keeps the rate it had."""

    rates: Rates


class RateCardView(RateCard):
    client_name: str | None
    # Names of the people and job roles in it, by their id
    names: dict[UUID, str]


class RateCards(BaseModel):
    items: list[RateCardView]


class ProjectRates(BaseModel):
    """The cards a project uses. The first that says anything about a person is the one."""

    currency: str | None
    cards: list[RateCardView]
    may_change: bool


async def _card_views(
    run: Runtime, org: OrgContext, found: Sequence[RateCard]
) -> list[RateCardView]:
    people = await names(run, org.org_id, {r.user_id for c in found for r in c.rates if r.user_id})
    clients = await client_names(run, org.org_id, {c.client_id for c in found if c.client_id})
    async with books(run, org) as tx:
        named = {r.id: r.name for r in await rates.roles(tx)}
    return [
        RateCardView(
            **c.model_dump(),
            client_name=clients.get(c.client_id) if c.client_id else None,
            names={
                i: (people | named)[i]
                for r in c.rates
                for i in (r.user_id, r.role_id)
                if i and i in people | named
            },
        )
        for c in found
    ]


async def _known(run: Runtime, org: OrgContext, wanted: Sequence[NewRate]) -> list[Rate]:
    people = {r.user_id for r in wanted if r.user_id}
    # People who left too: their earlier time still has to be billed
    if people - (await names(run, org.org_id, people)).keys():
        raise Problem(422, "unknown_person", "Someone in this list is not in the organization")
    return [Rate(**r.model_dump()) for r in wanted]


async def _may_change_card(run: Runtime, org: OrgContext, project_id: UUID | None) -> None:
    if project_id is None:
        await _administers(run, org)
    else:
        await require(run, org, "can_change_budget", project_id)
        await open_project(run, org.org_id, project_id)


@router.get("/rate-cards", operation_id="listRateCards")
async def list_rate_cards(org: InOrg, run: Run) -> RateCards:
    """Those of the organization and its clients."""
    await _administers(run, org)
    async with books(run, org) as tx:
        found = await rates.cards(tx)
    return RateCards(items=await _card_views(run, org, found))


@router.post("/rate-cards", status_code=201, operation_id="createRateCard")
async def create_rate_card(body: NewRateCard, org: InOrg, run: Run, repeat: Repeatable) -> RateCard:
    await _may_change_card(run, org, body.project_id)
    if body.client_id and body.client_id not in await client_names(
        run, org.org_id, [body.client_id]
    ):
        raise Problem(422, "unknown_client", "There is no such client")
    listed = await _known(run, org, body.rates)
    async with books(run, org) as tx:
        return await repeat.run(
            tx, body, RateCard,
            lambda: rates.add_card(
                tx, client_id=body.client_id, project_id=body.project_id, currency=body.currency,
                rates=listed,
            ),
        )  # fmt: skip


async def _card_to_change(run: Runtime, org: OrgContext, card_id: UUID) -> None:
    async with books(run, org) as tx:
        found = await rates.card(tx, card_id)
    if found.project_id:
        await run.authz.require_read(org.user_id, "can_view_budget", f"project:{found.project_id}")
    await _may_change_card(run, org, found.project_id)


@router.put("/rate-cards/{card_id}", operation_id="changeRateCard")
async def change_rate_card(
    card_id: UUID, body: RateCardChange, org: InOrg, run: Run, version: Version
) -> RateCard:
    await _card_to_change(run, org, card_id)
    listed = await _known(run, org, body.rates)
    try:
        async with books(run, org) as tx:
            return await rates.change_card(tx, card_id, version, listed)
    except Stale as e:
        raise conflict(e.current, e.version) from e


@router.delete("/rate-cards/{card_id}", status_code=204, operation_id="removeRateCard")
async def remove_rate_card(card_id: UUID, org: InOrg, run: Run) -> None:
    await _card_to_change(run, org, card_id)
    async with books(run, org) as tx:
        await rates.remove_card(tx, card_id)


@router.get("/projects/{project_id}/rates", operation_id="getProjectRates")
async def get_project_rates(project_id: UUID, org: InOrg, run: Run) -> ProjectRates:
    await require(run, org, "can_view_budget", project_id)
    project = await a_project(run, org.org_id, project_id)
    async with books(run, org) as tx:
        terms = await rates.terms(tx, project)
        found = await rates.cards(tx, terms.cards)
    if org.role not in ("owner", "administrator"):
        # What others earn elsewhere is not for whoever runs this one project
        here = await project_people(run, org.org_id, project_id)
        for c in found:
            if c.project_id is None:
                c.rates = [r for r in c.rates if r.user_id is None or r.user_id in here]
    return ProjectRates(
        currency=terms.currency,
        cards=await _card_views(run, org, found),
        may_change=await _leads(run, org, project_id),
    )


async def _leads(run: Runtime, org: OrgContext, project_id: UUID) -> bool:
    return await run.authz.allowed(
        org.user_id, "can_change_budget", f"project:{project_id}", change=False
    )


# --- budgets ----------------------------------------------------------------


class BudgetView(Budget):
    used: Use
    may_change: bool


class NewBudget(Body):
    """In money or in hours, or in neither while nothing is agreed."""

    kind: Kind
    currency: Currency
    amount_minor: int | None = Field(default=None, ge=1, le=10**15)
    seconds: int | None = Field(default=None, ge=3600, le=36 * 10**9)
    thresholds: list[Annotated[int, Field(ge=1, le=500)]] = Field(
        default=list(budgets.USUAL), max_length=10, description="Percent used at which to tell"
    )

    @model_validator(mode="after")
    def _one_measure(self) -> Self:
        if self.amount_minor and self.seconds:
            raise ValueError("a budget is in money or in hours, not both")
        return self


async def _budget(run: Runtime, org: OrgContext, project_id: UUID) -> BudgetView:
    project = await a_project(run, org.org_id, project_id)
    async with books(run, org) as tx:
        terms = await rates.terms(tx, project)
        found, used = await budgets.get(tx, terms), await budgets.use(tx, terms)
    return BudgetView(
        **found.model_dump(), used=used, may_change=await _leads(run, org, project_id)
    )


@router.get("/projects/{project_id}/budget", operation_id="getBudget")
async def get_budget(project_id: UUID, org: InOrg, run: Run, response: Response) -> BudgetView:
    await require(run, org, "can_view_budget", project_id)
    found = await _budget(run, org, project_id)
    response.headers["ETag"] = etag(found.version)
    return found


@router.put("/projects/{project_id}/budget", operation_id="setBudget")
async def set_budget(
    project_id: UUID, body: NewBudget, org: InOrg, run: Run, version: Version
) -> BudgetView:
    """If-Match holds 0 the first time."""
    await require(run, org, "can_change_budget", project_id)
    project = await open_project(run, org.org_id, project_id)
    try:
        async with books(run, org) as tx:
            await budgets.put(
                tx, await rates.settle(tx, project), version, kind=body.kind,
                currency=body.currency, amount_minor=body.amount_minor, seconds=body.seconds,
                thresholds=set(body.thresholds),
            )  # fmt: skip
    except Stale as e:
        raise conflict(e.current, e.version) from e
    return await _budget(run, org, project_id)


# --- expenses ---------------------------------------------------------------

What = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Amount = Annotated[int, Field(ge=1, le=10**12)]


class NewExpense(Body):
    project_id: UUID
    spent_on: Worked
    description: What
    amount_minor: Amount
    # Sent back so nobody enters euros where the project counts in yen
    currency: Currency
    billable: bool = True
    # Uploaded before, as a receipt
    receipt_id: UUID | None = None


class ExpenseChange(Body):
    spent_on: Worked | None = None
    description: What | None = None
    amount_minor: Amount | None = None
    billable: bool | None = None
    # Null takes it off, and erases it
    receipt_id: UUID | None = None

    @model_validator(mode="after")
    def _all_stay_set(self) -> Self:
        if any(getattr(self, f) is None for f in self.model_fields_set - {"receipt_id"}):
            raise ValueError("only the receipt can be empty")
        return self


class Receipt(BaseModel):
    id: UUID
    name: str
    state: Literal["scanning", "ready", "blocked"]
    # Of the version that can be opened. Null while there is none
    number: int | None


class ExpenseView(Expense):
    person: str
    receipt: Receipt | None


class ProjectExpenses(Page[ExpenseView]):
    # What new ones are in. Null until the project has a client or a budget
    currency: str | None


@router.get("/expenses", operation_id="listExpenses")
async def list_expenses(
    org: InOrg, run: Run, project_id: UUID, limit: Limit = 50, cursor: str | None = None
) -> ProjectExpenses:
    """Everyone's, for leads and managers. Others see their own."""
    project_key = f"project:{project_id}"
    await run.authz.require_read(org.user_id, "can_view_internal", project_key)
    project = await a_project(run, org.org_id, project_id)
    all_ = await run.authz.allowed(org.user_id, "can_view_budget", project_key, change=False)
    after = decode_cursor(cursor, (date.fromisoformat, UUID)) if cursor else None
    async with books(run, org) as tx:
        terms = await rates.terms(tx, project)
        found = await expenses.find(
            tx, project_id, user_id=None if all_ else org.user_id,
            after=(after[0], after[1]) if after else None, limit=limit + 1,
        )  # fmt: skip
    page, more = found[:limit], len(found) > limit
    people = await names(run, org.org_id, {x.user_id for x in page})
    slips = await receipts(run, org.org_id, {x.receipt_id for x in page if x.receipt_id})
    return ProjectExpenses(
        items=[
            ExpenseView(
                **x.model_dump(),
                person=people.get(x.user_id, ""),
                receipt=Receipt.model_validate(slips[x.receipt_id], from_attributes=True)
                if x.receipt_id in slips
                else None,
            )
            for x in page
        ],
        next_cursor=encode_cursor(page[-1].spent_on, page[-1].id) if more else None,
        currency=terms.currency,
    )


async def _receipt(run: Runtime, org: OrgContext, receipt_id: UUID, project_id: UUID) -> None:
    """Only one's own, and of this project: it opens to those who look after its money."""
    found = (await receipts(run, org.org_id, [receipt_id])).get(receipt_id)
    if found is None or found.project_id != project_id or found.uploaded_by != org.user_id:
        raise Problem(422, "unknown_receipt", "Upload the receipt for this project first")


@router.post("/expenses", status_code=201, operation_id="addExpense")
async def add_expense(body: NewExpense, org: InOrg, run: Run, repeat: Repeatable) -> Expense:
    await require(run, org, "can_log_time", body.project_id)
    project = await open_project(run, org.org_id, body.project_id)
    if body.receipt_id:
        await _receipt(run, org, body.receipt_id, body.project_id)
    async with books(run, org) as tx:
        currency = (await rates.settle(tx, project)).currency
        if currency is None:
            raise Problem(409, "no_currency", "Give the project a client or a budget first")
        if currency != body.currency:
            raise Problem(
                409, "other_currency", "This project counts in another currency", currency=currency
            )
        return await repeat.run(tx, body, Expense, lambda: expenses.add(tx, **body.model_dump()))


async def _expense(run: Runtime, org: OrgContext, expense_id: UUID) -> Expense:
    """The caller's own, or one of a project whose money they look after."""
    async with books(run, org) as tx:
        found = await expenses.get(tx, expense_id)
    if found.user_id != org.user_id:
        await run.authz.require_read(org.user_id, "can_view_budget", f"project:{found.project_id}")
    return found


@router.patch("/expenses/{expense_id}", operation_id="changeExpense")
async def change_expense(
    expense_id: UUID, body: ExpenseChange, org: InOrg, run: Run, version: Version
) -> Expense:
    now = await _expense(run, org, expense_id)
    await require(run, org, "can_log_time", now.project_id)
    await open_project(run, org.org_id, now.project_id)
    if "receipt_id" in body.model_fields_set and body.receipt_id != now.receipt_id:
        if now.user_id != org.user_id:
            raise Problem(403, "not_allowed", "Only the person who paid can change the receipt")
        if body.receipt_id:
            await _receipt(run, org, body.receipt_id, now.project_id)
    try:
        async with books(run, org) as tx:
            after = await expenses.change(
                tx, expense_id, version, body.model_dump(exclude_unset=True)
            )
    except Stale as e:
        raise conflict(e.current, e.version) from e
    if now.receipt_id and after.receipt_id != now.receipt_id:
        await drop_receipt(run, org.org_id, org.user_id, now.receipt_id)
    return after


@router.delete("/expenses/{expense_id}", status_code=204, operation_id="removeExpense")
async def remove_expense(expense_id: UUID, org: InOrg, run: Run) -> None:
    now = await _expense(run, org, expense_id)
    await require(run, org, "can_log_time", now.project_id)
    await not_archived(run, org.org_id, now.project_id)
    async with books(run, org) as tx:
        gone = await expenses.remove(tx, expense_id)
    if gone.receipt_id:
        await drop_receipt(run, org.org_id, org.user_id, gone.receipt_id)


async def _decide(
    run: Runtime, org: OrgContext, expense_id: UUID, version: int, wanted: bool
) -> Expense:
    now = await _expense(run, org, expense_id)
    await require(run, org, "can_approve_time", now.project_id)
    if wanted and now.user_id == org.user_id and await approvers(run, org.org_id) - {org.user_id}:
        raise Problem(403, "own_expense", "Someone else has to approve your own expenses")
    try:
        async with books(run, org) as tx:
            return await expenses.approve(tx, expense_id, version, wanted)
    except Stale as e:
        raise conflict(e.current, e.version) from e


@router.post("/expenses/{expense_id}/approve", operation_id="approveExpense")
async def approve_expense(expense_id: UUID, org: InOrg, run: Run, version: Version) -> Expense:
    return await _decide(run, org, expense_id, version, True)


@router.post("/expenses/{expense_id}/reopen", operation_id="reopenExpense")
async def reopen_expense(expense_id: UUID, org: InOrg, run: Run, version: Version) -> Expense:
    return await _decide(run, org, expense_id, version, False)
