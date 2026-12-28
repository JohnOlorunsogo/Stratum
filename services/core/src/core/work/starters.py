"""Templates that come with Stratum, so a new organization has a plan to begin with. A project made
from one can be saved as a template of the organization, and that is where changes go. What is in
them stands in `starter_plans`."""

from collections import Counter
from functools import cache

from pydantic import BaseModel

from core.kit.errors import Problem, not_found
from core.work import starter_plans
from core.work.outline import Draft, Outline, Role


class Starter(BaseModel):
    key: str
    name: str
    description: str
    # The field of work it belongs to
    category: str
    # What else people may look for it by
    words: list[str]
    outline: Outline


class StarterTask(BaseModel):
    title: str
    # 1 for a phase, 2 for what is in it, 3 for a part of that
    level: int
    role: str | None
    # Working days. None for a milestone
    days: int | None


class StarterDetail(Starter):
    tasks: list[StarterTask]


@cache
def every() -> tuple[Starter, ...]:
    """By field of work and name. Without their tasks, because there are many."""
    found = [_starter(key) for key in starter_plans.every()]
    return tuple(sorted(found, key=lambda s: (s.category.casefold(), s.name.casefold())))


def get(key: str) -> StarterDetail:
    if key not in starter_plans.every():
        raise not_found()
    plan = draft(key)
    names = {r.key: r.name for r in plan.roles}
    levels = list[int]()
    for t in plan.tasks:
        levels.append(1 if t.parent is None else levels[t.parent] + 1)
    return StarterDetail(
        **dict(_starter(key)),
        tasks=[
            StarterTask(
                title=t.title, level=level, role=names[t.role] if t.role else None, days=t.days
            )
            for t, level in zip(plan.tasks, levels, strict=True)
        ],
    )


def _starter(key: str) -> Starter:
    plan = starter_plans.every()[key]
    return Starter(
        key=key, name=plan.name, description=plan.description, category=plan.category,
        words=plan.words, outline=draft(key).outline(),
    )  # fmt: skip


@cache
def draft(key: str) -> Draft:
    if key not in starter_plans.every():
        raise Problem(422, "unknown_template", "There is no such starter plan")
    plan = starter_plans.every()[key]
    counted = Counter(t.role for t in plan.tasks if t.role)
    return Draft(
        description=plan.description, calendar_id=None, statuses=plan.statuses,
        due=max(t.due for t in plan.tasks if t.due is not None), labels=plan.labels,
        fields=plan.fields,
        roles=[
            Role(key=k, name=plan.roles[k], user_id=None, tasks=n) for k, n in counted.most_common()
        ],
        tasks=plan.tasks, links=plan.links,
    )  # fmt: skip
