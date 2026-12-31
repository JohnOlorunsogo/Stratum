"""The draft of a project's next status, for its lead, who changes and posts it.

It gets what happened since the last one: tasks, dates, what waits for the client, and the budget.
Never who did or missed something. Whether the project is on track the lead says, not a model.
"""

from collections.abc import Collection, Iterator
from datetime import date, datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, model_validator

from core.ai.facts import Fact, Sentence, Source
from core.ai.features import Brief, Feature, Scope
from core.collaboration.public import still_asked_since
from core.file.public import file_facts
from core.kit.errors import not_found
from core.time_budget.public import budget_uses
from core.work.public import ProjectNews, may_post_status, news_of, task_facts

_RULES = """\
You draft the status of one project. Its lead reads your draft, changes it and posts it to \
everyone who works on the project.
- Write at most six short sentences, and only one or two when little happened. Together they \
should read as one text.
- Write only about what you are told to, in that order. Do not say that the project goes on.
- Tasks of which the same is so belong in one sentence.
- Put the titles of tasks and files in quotation marks: “{F9.title}”.
- Do not list everything. Name the few tasks that matter, each in a sentence that says what became \
of it.
- Never say why something is late, or what follows from it, unless a fact says so.
- Never say that the project is on track or at risk. The lead decides that.
- The last status is only there so that you do not repeat it. If nothing has happened since, write \
nothing."""

_STATUS = {
    "planned": "planned and has not begun", "active": "going on", "on_hold": "on hold",
    "completed": "completed",
}  # fmt: skip
_HEALTH = {"on_track": "on track", "at_risk": "at risk", "off_track": "off track"}
# Nobody reads more of them
_MOST = 10
# Milestones still to come
_AHEAD = 3


class StatusDraft(BaseModel):
    sentences: list[Sentence]

    @model_validator(mode="after")
    def _short(self) -> Self:
        if len(self.sentences) > _MOST:
            raise ValueError(f"at most {_MOST} sentences")
        return self


def _day(day: date | datetime) -> str:
    return f"{day.day} {day:%B %Y}"


def _tasks(n: int) -> str:
    """The word stands beside the figure and not in it, or a model says it twice."""
    return "task" if n == 1 else "tasks"


def _of_project(project_id: UUID, news: ProjectNews) -> Iterator[Fact]:
    def fact(says: str, **values: str) -> Fact:
        return Fact(kind="project", of=project_id, says=says, values=values)

    yield fact("The project is called {name}. " + f"It is {_STATUS[news.status]}.", name=news.name)
    if news.was_due_on and news.due_on:
        yield fact(
            "The project is now due on {due}, no longer on {before}.",
            before=_day(news.was_due_on), due=_day(news.due_on),
        )  # fmt: skip
    elif news.was_due_on:
        says = "The project was due on {before}. It has no date any more."
        yield fact(says, before=_day(news.was_due_on))
    elif news.due_on:
        yield fact("The project is due on {due}.", due=_day(news.due_on))
    if news.last:
        yield fact(
            f"The last status is from {{day}}. It said that the project is"
            f" {_HEALTH[news.last.health]}, and: {{text}}",
            day=_day(news.last.at), text=news.last.reason,
        )  # fmt: skip
        since = "since the last status"
    else:
        yield fact(
            "No status was posted yet. The project was added on {day}.", day=_day(news.since)
        )
        since = "since then"
    yield fact(
        f"Finished {since}: {{finished}} {_tasks(news.finished_count)}."
        f" Added: {{added}} {_tasks(news.added_count)}.",
        finished=str(news.finished_count),
        added=str(news.added_count),
    )


def _of_tasks(
    project_id: UUID, news: ProjectNews, today: date, asked: dict[UUID, datetime]
) -> Iterator[Fact]:
    def fact(of: UUID, says: str, title: str, **values: str) -> Fact:
        return Fact(kind="task", of=of, says=says, values={"title": title, **values})

    def more(count: int, listed: int, what: str) -> Iterator[Fact]:
        if count > listed:
            yield Fact(
                kind="project", of=project_id,
                says=f"Not listed here: {{more}} more {_tasks(count - listed)} {what}.",
                values={"more": str(count - listed)},
            )  # fmt: skip

    for t in news.finished:
        what = (
            "The milestone {title} was reached" if t.milestone else "The task {title} was finished"
        )
        yield fact(t.id, what + " on {day}.", t.title, day=_day(t.at))
    yield from more(news.finished_count, len(news.finished), "that were finished")
    for p in news.now.late_items:
        assert p.due_on is not None  # noqa: S101
        late = (today - p.due_on).days
        yield fact(
            p.id, "{title} was due on {due}. It is {late} "
            f"{'day' if late == 1 else 'days'} late and not done.", p.title,
            due=_day(p.due_on), late=str(late),
        )  # fmt: skip
    yield from more(news.now.late, len(news.now.late_items), "that are late")
    for m in news.moved:
        if m.after:
            yield fact(
                m.id, "{title} is now planned for {after}, no longer for {before}.", m.title,
                before=_day(m.before), after=_day(m.after),
            )  # fmt: skip
        else:
            says = "{title} was planned for {before}. It has no date any more."
            yield fact(m.id, says, m.title, before=_day(m.before))
    yield from more(news.moved_count, len(news.moved), "with another date than before")
    for p in news.now.waiting_items:
        if p.id in asked:
            says = "On {day} the client was asked to approve {title}. They have not decided yet."
            yield fact(p.id, says, p.title, day=_day(asked[p.id]))
        else:
            yield fact(p.id, "{title} waits for the client.", p.title)
    yield from more(news.now.waiting, len(news.now.waiting_items), "that wait for the client")
    for p in news.ahead[:_AHEAD]:
        if p.due_on:
            says = "A milestone that comes next is {title}. It is due on {due}."
            yield fact(p.id, says, p.title, due=_day(p.due_on))


def _topics(news: ProjectNews, kinds: Collection[str]) -> list[str]:
    """What there is to write about. A model that is told of something else makes it up."""
    now = news.now
    return [
        what
        for there, what in (
            (news.finished_count, "what was finished"),
            (news.added_count and not news.finished_count, "how many tasks were added"),
            (now.late, "what is late and for how long"),
            (news.was_due_on, "the new date of the project"),
            (news.moved_count, "what got another date or lost it"),
            (now.waiting or "file" in kinds, "what waits for the client"),
            ("budget" in kinds, "the budget"),
            (any(m.due_on for m in news.ahead), "the milestone that comes next"),
        )
        if there
    ] or ["how the project stands"]


async def _may_see_budget(scope: Scope) -> bool:
    return await scope.run.authz.allowed(
        scope.org.user_id, "can_view_budget", f"project:{scope.project_id}", change=False
    )


async def _prepare(scope: Scope) -> Brief:
    run, org_id, project_id = scope.run, scope.org.org_id, scope.project_id
    news = await news_of(run, org_id, project_id, scope.today)
    if news is None:
        raise not_found()
    asked = {
        a.about_id: a.asked_at
        for a in await still_asked_since(run, org_id, [project_id])
    }  # fmt: skip
    facts = [
        *_of_project(project_id, news),
        *_of_tasks(project_id, news, scope.today, asked),
    ]
    files = await file_facts(run, org_id, asked)
    facts += [
        Fact(
            kind="file", of=f.id, values={"name": f.name, "day": _day(asked[f.id])},
            says="On {day} the client was asked to approve the file {name}. They have not decided"
            " yet.",
        )
        for f in sorted(files.values(), key=lambda f: asked[f.id])[:_MOST]
        if f.project_id == project_id
    ]  # fmt: skip
    if await _may_see_budget(scope):
        facts += [
            Fact(
                kind="budget", of=project_id, says="{percent} of the budget is used.",
                values={"percent": f"{b.percent}%"},
            )
            for b in await budget_uses(run, org_id, [project_id])
        ]  # fmt: skip
    # A model that is asked for a text writes one, also about nothing
    quiet = news.quiet and not any(at > news.since for at in asked.values())
    return Brief(
        f"Today is {_day(scope.today)}. Draft the next status of this project. Write about"
        f" {', then '.join(_topics(news, {f.kind for f in facts}))}."
        " There is nothing else to report.", facts,
        known=StatusDraft(sentences=[]) if quiet else None,
    )  # fmt: skip


async def _sees(scope: Scope, sources: Collection[Source]) -> set[Source]:
    """Whoever may post a status may see the inside of the project. What was moved elsewhere since
    is no longer part of it."""
    run, org_id, here = scope.run, scope.org.org_id, scope.project_id
    tasks = await task_facts(run, org_id, [s.id for s in sources if s.kind == "task"])
    files = await file_facts(run, org_id, [s.id for s in sources if s.kind == "file"])
    seen = {Source("task", t.id) for t in tasks.values() if t.project_id == here}
    seen |= {Source("file", f.id) for f in files.values() if f.project_id == here}
    seen.add(Source("project", here))
    if Source("budget", here) in sources and await _may_see_budget(scope):
        seen.add(Source("budget", here))
    return seen


STATUS_DRAFT = Feature(
    name="status_draft",
    # It looks nothing up: all that it needs is little enough to give at once
    needs="basic",
    rules=_RULES,
    may=may_post_status,
    prepare=_prepare,
    sees=_sees,
    shape=StatusDraft,
    answer_tokens=4_000,
    all_tokens=60_000,
)
