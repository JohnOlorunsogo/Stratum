"""Templates that come with Stratum, so a new organization has a plan to begin with. A project made
from one can be saved as a template of the organization, and that is where changes go."""

from collections import Counter
from functools import cache
from typing import NamedTuple

from pydantic import BaseModel

from core.kit.errors import Problem
from core.work.outline import Draft, DraftLink, DraftTask, Outline, Role, key_of
from core.work.projects import DEFAULT_WORKFLOW


class Starter(BaseModel):
    key: str
    name: str
    description: str
    outline: Outline


class _Task(NamedTuple):
    title: str
    role: str
    # Working days. None at all makes it a milestone
    days: int
    hours: int
    after: tuple[str, ...] = ()


class _Plan(NamedTuple):
    name: str
    description: str
    phases: dict[str, tuple[_Task, ...]]


_LEAD, _DESIGNER, _DEVELOPER = "Project lead", "Designer", "Developer"
_WRITER, _STRATEGIST = "Writer", "Strategist"
_CONSULTANT, _ANALYST = "Consultant", "Analyst"

_PLANS = {
    "website": _Plan(
        "New website",
        "From kickoff to launch in about eight weeks: research, design, content, build, tests.",
        {
            "Discover": (
                _Task("Kickoff with the client", _LEAD, 1, 3),
                _Task("Interview users and stakeholders", _DESIGNER, 4, 20,
                      ("Kickoff with the client",)),
                _Task("Review the current site", _DEVELOPER, 2, 10, ("Kickoff with the client",)),
                _Task("Agree on goals and scope", _LEAD, 2, 8,
                      ("Interview users and stakeholders", "Review the current site")),
            ),
            "Design": (
                _Task("Site map and page outlines", _DESIGNER, 4, 24,
                      ("Agree on goals and scope",)),
                _Task("Visual design", _DESIGNER, 7, 44, ("Site map and page outlines",)),
                _Task("Client review of the design", _LEAD, 3, 4, ("Visual design",)),
                _Task("Design approved", _LEAD, 0, 0, ("Client review of the design",)),
            ),
            "Content": (
                _Task("Write the page copy", _WRITER, 8, 40, ("Site map and page outlines",)),
                _Task("Choose and prepare images", _DESIGNER, 3, 12, ("Design approved",)),
            ),
            "Build": (
                _Task("Set up hosting and the content system", _DEVELOPER, 2, 12,
                      ("Agree on goals and scope",)),
                _Task("Build the page templates", _DEVELOPER, 9, 60,
                      ("Design approved", "Set up hosting and the content system")),
                _Task("Enter the content", _WRITER, 3, 16,
                      ("Build the page templates", "Write the page copy",
                       "Choose and prepare images")),
            ),
            "Go live": (
                _Task("Test on phones, browsers and with a screen reader", _DEVELOPER, 3, 18,
                      ("Enter the content",)),
                _Task("Client review of the site", _LEAD, 3, 4, ("Enter the content",)),
                _Task("Fix what the reviews found", _DEVELOPER, 3, 18,
                      ("Test on phones, browsers and with a screen reader",
                       "Client review of the site")),
                _Task("Launch", _DEVELOPER, 0, 0, ("Fix what the reviews found",)),
                _Task("Show the client how to run it", _LEAD, 1, 4, ("Launch",)),
            ),
        },
    ),
    "brand": _Plan(
        "Brand identity",
        "Strategy, three directions and one finished identity with guidelines, in about six"
        " weeks.",
        {
            "Understand": (
                _Task("Kickoff with the client", _LEAD, 1, 3),
                _Task("Workshop about the brand", _STRATEGIST, 1, 8, ("Kickoff with the client",)),
                _Task("Look at competitors and audience", _STRATEGIST, 4, 20,
                      ("Kickoff with the client",)),
                _Task("Write the brand strategy", _STRATEGIST, 3, 16,
                      ("Workshop about the brand", "Look at competitors and audience")),
                _Task("Strategy approved", _LEAD, 0, 0, ("Write the brand strategy",)),
            ),
            "Explore": (
                _Task("Sketch three directions", _DESIGNER, 6, 40, ("Strategy approved",)),
                _Task("Tone of voice", _WRITER, 4, 16, ("Strategy approved",)),
                _Task("Present the directions", _LEAD, 1, 4,
                      ("Sketch three directions", "Tone of voice")),
                _Task("Direction chosen", _LEAD, 0, 0, ("Present the directions",)),
            ),
            "Refine": (
                _Task("Finish the logo, colors and type", _DESIGNER, 5, 32, ("Direction chosen",)),
                _Task("Try it on real items", _DESIGNER, 3, 20,
                      ("Finish the logo, colors and type",)),
                _Task("Client review", _LEAD, 3, 4, ("Try it on real items",)),
            ),
            "Deliver": (
                _Task("Write the guidelines", _WRITER, 4, 24, ("Client review",)),
                _Task("Prepare the final files", _DESIGNER, 2, 12, ("Client review",)),
                _Task("Handover", _LEAD, 0, 0,
                      ("Write the guidelines", "Prepare the final files")),
            ),
        },
    ),
    "advice": _Plan(
        "Consulting engagement",
        "A question answered in about six weeks: evidence, options, a recommendation and next"
        " steps.",
        {
            "Frame": (
                _Task("Kickoff with the client", _LEAD, 1, 3),
                _Task("Agree on the question and the plan", _LEAD, 2, 10,
                      ("Kickoff with the client",)),
                _Task("Ask for data and documents", _ANALYST, 1, 4, ("Kickoff with the client",)),
            ),
            "Find out": (
                _Task("Interview people involved", _CONSULTANT, 6, 36,
                      ("Agree on the question and the plan",)),
                _Task("Analyze the data", _ANALYST, 7, 44,
                      ("Agree on the question and the plan", "Ask for data and documents")),
                _Task("Share first findings", _LEAD, 1, 6,
                      ("Interview people involved", "Analyze the data")),
            ),
            "Recommend": (
                _Task("Work out the options", _CONSULTANT, 4, 28, ("Share first findings",)),
                _Task("Estimate cost and benefit", _ANALYST, 3, 20, ("Work out the options",)),
                _Task("Draft the report", _CONSULTANT, 4, 28, ("Estimate cost and benefit",)),
                _Task("Client review of the draft", _LEAD, 3, 4, ("Draft the report",)),
            ),
            "Close": (
                _Task("Finish the report", _CONSULTANT, 2, 14, ("Client review of the draft",)),
                _Task("Present to the board", _LEAD, 0, 0, ("Finish the report",)),
                _Task("Plan the next steps with the client", _LEAD, 2, 8,
                      ("Present to the board",)),
            ),
        },
    ),
}  # fmt: skip


def every() -> list[Starter]:
    return [
        Starter(key=k, name=p.name, description=p.description, outline=draft(k).outline())
        for k, p in _PLANS.items()
    ]


@cache
def draft(key: str) -> Draft:
    """Each task begins as soon as those it waits for allow."""
    if key not in _PLANS:
        raise Problem(422, "unknown_template", "There is no such starter plan")
    plan = _PLANS[key]
    out, links = list[DraftTask](), list[DraftLink]()
    place = dict[str, int]()

    def blank(title: str, **more: object) -> DraftTask:
        values: dict[str, object] = {
            "parent": None, "status": 0, "labels": [], "title": title, "description": None,
            "priority": 2, "role": None, "start": None, "due": None, "days": None,
            "milestone": False, "estimate_secs": None, "custom": {},
        }  # fmt: skip
        return DraftTask.model_validate(values | more)

    for name, parts in plan.phases.items():
        phase = len(out)
        out.append(blank(name))
        for t in parts:
            ends = [out[place[b]].due or 0 for b in t.after]
            here = place[t.title] = len(out)
            links += [DraftLink(before=place[b], after=here, kind="FS", lag=0) for b in t.after]
            start = max(ends) + (1 if t.days else 0) if ends else 0
            when = {"start": start, "due": start + t.days - 1, "days": t.days} if t.days else {
                "due": start, "milestone": True
            }  # fmt: skip
            out.append(
                blank(t.title, parent=phase, role=key_of(t.role),
                      estimate_secs=t.hours * 3600 or None, **when)
            )  # fmt: skip
        inside = out[phase + 1 :]
        start = min(t.due if t.start is None else t.start for t in inside if t.due is not None)
        due = max(t.due for t in inside if t.due is not None)
        out[phase] = blank(name, start=start, due=due, days=due - start + 1)
    counted = Counter(t.role for parts in plan.phases.values() for t in parts)
    return Draft(
        description=plan.description, calendar_id=None, statuses=list(DEFAULT_WORKFLOW),
        due=max(t.due for t in out if t.due is not None), labels=[], fields=[],
        roles=[
            Role(key=key_of(r), name=r, user_id=None, tasks=n) for r, n in counted.most_common()
        ],
        tasks=out, links=links,
    )  # fmt: skip
