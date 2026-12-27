"""The events the time and budget module publishes."""

from uuid import UUID

from pydantic import Field

from core.kit import events
from core.kit.events import EventData


class TimeData(EventData):
    # Whose time it is
    people: list[UUID] = Field(default=[])


TIME_CHANGED = events.define("time.entry.changed", "time.events", TimeData)
SHEET_SUBMITTED = events.define("time.timesheet.submitted", "time.events", TimeData)
SHEET_WITHDRAWN = events.define("time.timesheet.withdrawn", "time.events", TimeData)
SHEET_APPROVED = events.define("time.timesheet.approved", "time.events", TimeData)
SHEET_RETURNED = events.define("time.timesheet.returned", "time.events", TimeData)


class ThresholdData(EventData):
    percent: int


# About a rate card. Under its project, or under the organization when it serves several
RATES_CHANGED = events.define("time.rates.changed", "time.events", EventData)
BUDGET_CHANGED = events.define("time.budget.changed", "time.events", EventData)
THRESHOLD_REACHED = events.define("time.budget.threshold_reached", "time.events", ThresholdData)
EXPENSE_CHANGED = events.define("time.expense.changed", "time.events", TimeData)
BILLED = events.define("time.billing.changed", "time.events", EventData)
