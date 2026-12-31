"""What each plan includes, and the one place where that is checked.

Reaching a limit refuses the next thing. It never hides or removes what is there, and an
organization whose time is over can still be read, exported, paid for and left.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Self

from core.kit.config import settings
from core.kit.errors import Problem

Plan = Literal["trial", "team", "business", "enterprise"]
Feature = Literal["budgets", "time_approval", "single_sign_on", "ai"]
What = Literal["people", "guests", "storage"]

TRIAL = timedelta(days=30)
# To put a failed payment right. A card runs out more often than a customer leaves
GRACE = timedelta(days=14)
_SOON = timedelta(days=7)
_GB = 10**9
_ALL: frozenset[Feature] = frozenset({"budgets", "time_approval", "single_sign_on", "ai"})


@dataclass(frozen=True)
class Terms:
    features: frozenset[Feature]
    # Everyone who is not a guest
    people: int | None
    storage: int = 0
    storage_a_person: int = 0
    guests_a_person: int = 10


TERMS: dict[Plan, Terms] = {
    "trial": Terms(_ALL, people=None, storage=10 * _GB),
    "team": Terms(frozenset(), people=50, storage_a_person=10 * _GB),
    "business": Terms(_ALL, people=None, storage_a_person=50 * _GB),
    "enterprise": Terms(_ALL, people=None, storage_a_person=100 * _GB),
}

# By the name each change has in the API. A test fails when one of them does not exist
NEEDS: dict[str, Feature] = {
    **dict.fromkeys(("setBudget", "createRateCard", "changeRateCard"), "budgets"),
    **dict.fromkeys(("saveSingleSignOn", "saveSamlSignOn"), "single_sign_on"),
    **dict.fromkeys(("submitWeek", "approveTimesheet", "returnTimesheet"), "time_approval"),
}
# What still works once the time is over, besides all reading
ALWAYS = frozenset({
    # Paying, taking everything along, and leaving
    "exportAuditEvents", "askForWholeExport", "openWholeExport", "removeWholeExport",
    "exportProject", "exportBilling", "removeMember", "transferOwnership",
    "startPayment", "changePlan", "cancelPlan", "keepPlan", "openInvoices", "checkPayment",
    "closeOrganization", "keepOrganization",
    # Closing doors
    "allowSupport", "endSupport", "withdrawInvitation", "withdrawClientInvitation",
    "removeProjectMember", "removeDomain",
    "resetSignIn", "unlockMember", "changeMember", "endApiKey", "removeSingleSignOn",
    "changeSingleSignOn",
    # Switching it on asks for a plan that runs and includes it: core/ai/api.py
    "changeAiSetting", "removeAiConnection", "stopAiRun", "deleteAiRecords",
    # A person's own
    "readNotifications", "changeNotificationPreferences", "chooseAsUsual", "chooseForProject",
    "stopTimer", "discardTimer",
})  # fmt: skip


@dataclass(frozen=True)
class Standing:
    """What an organization has. It comes with every request that enters one."""

    plan: Plan
    # When it becomes read-only. None: not at all
    ends_at: datetime | None
    # Agreed with one customer. These win over what the plan says
    agreed: Mapping[str, int]

    @classmethod
    def of(cls, row: Any) -> Self:
        return cls(row.plan, row.ends_at, row.agreed)

    @property
    def over(self) -> bool:
        # Where nothing can be bought, nothing runs out
        return settings().sells and self.ends_at is not None and self.ends_at <= datetime.now(UTC)

    @property
    def ending(self) -> bool:
        """Soon enough to say so on every page."""
        return (
            settings().sells and self.ends_at is not None
            and self.ends_at <= datetime.now(UTC) + _SOON
        )  # fmt: skip

    def has(self, feature: Feature) -> bool:
        return not settings().sells or feature in TERMS[self.plan].features

    def most(self, what: What, people: int) -> int | None:
        """`people` is how many belong to it now, guests left out. None: no limit."""
        if what in self.agreed:
            return self.agreed[what]
        if not settings().sells:
            return None
        terms, people = TERMS[self.plan], max(people, 1)
        if what == "people":
            return terms.people
        if what == "guests":
            return terms.guests_a_person * people
        return terms.storage + terms.storage_a_person * people

    def allow(self, operation: str, *, guest: bool = False) -> None:
        """Before every change."""
        if operation not in ALWAYS:
            self.still_runs(guest=guest)
        if needed := NEEDS.get(operation):
            self.need(needed)

    def still_runs(self, *, guest: bool = False) -> None:
        if self.over:
            if guest:
                # What it pays is not for its clients to know
                raise Problem(402, "plan_ended", "Nothing can be changed here for now")
            title = "The trial is over" if self.plan == "trial" else "The subscription has ended"
            raise Problem(402, "plan_ended", f"{title}, so nothing can be changed here for now")

    def need(self, feature: Feature) -> None:
        if not self.has(feature):
            raise Problem(402, "not_in_plan", "Your plan does not include this", feature=feature)

    def room(self, what: What, people: int, used: int) -> None:
        """`used` counts what is about to be added too."""
        most = self.most(what, people)
        if most is not None and used > most:
            raise Problem(
                402, "limit_reached", _FULL[what], limit=what, most=most, plan=self.plan
            )  # fmt: skip


_FULL: dict[What, str] = {
    "people": "Your plan has no room for more people",
    "guests": "Your plan has no room for more clients",
    "storage": "There is no room for this file in your plan",
}
