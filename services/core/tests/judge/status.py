"""Lets a real model draft statuses and looks whether they are right: `make judge`.

By hand, because it takes a while and may cost money. Which model stands in the environment or in
services/core/.env.judge, which is not in Git:

    JUDGE_MODEL     its name
    JUDGE_ADDRESS   where it is. A box near you needs one. Left out: the usual one of the format
    JUDGE_SPEAKS    openai (left out) or anthropic
    JUDGE_KEY       of a cloud. Without one, the address is taken for a box on our own network

`JUDGE_TIMES=1` is a quick look, `-k "quiet"` takes only some of the tasks. It goes through the real
worker with all its checks. What it looks at is plain code too: whether the draft speaks of what
matters, and says nothing that the facts do not. How it reads, a person has to say: all are printed.
"""

import dataclasses
import re
import time
from collections.abc import Collection
from datetime import timedelta
from typing import Any
from uuid import UUID

import pytest
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.ext.asyncio import AsyncEngine

from core.ai import status_draft
from core.ai.facts import Source
from core.ai.features import Scope
from core.ai.offer import FEATURES
from core.ai.running import run_next
from core.ai.status_draft import _day
from core.collaboration.approvals import Asked
from core.file.public import FileFacts
from core.kit.config import Box, settings
from core.kit.db import Module
from tests.judge.status_tasks import NOTHING, NOW, SOMETHING, TODAY, UNSEEN, Job
from tests.test_ai import _stopped_again  # noqa: F401
from tests.test_ai_connections import add, on
from tests.test_ai_proposals import proposal
from tests.test_ai_runs import _nothing_waits, ask_ai, of, owner, steps  # noqa: F401
from tests.world import World


class Judged(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JUDGE_", env_file=".env.judge", extra="ignore")

    model: str
    address: str | None = None
    speaks: str = "openai"
    key: SecretStr | None = None
    times: int = 3


JUDGED = Judged()  # type: ignore[call-arg]
_LONGEST = 6
_NOT = re.compile(
    r"\b(?:not|n[o']t|never)(?: yet| been| fully)* (?:done|finished|completed?)\b", re.I
)
# Words that need a fact with one of these
_NEEDS = {
    "the client": (r"\bclient\b", "client"),
    "what waits": (r"\b(?:waits?|waiting|awaits?|awaiting)\b", "waits|approve"),
    "what comes next": (r"\bnext\b", "comes next"),
    "another date": (
        r"\b(?:moved|rescheduled|postponed|shifted|delayed|new (?:due )?date|new deadline)\b",
        "no longer (?:on|for)|no date any",
    ),
}
# Once the real titles are taken out
_TITLE = re.compile(r'["“„«]\s?…[.,]?\s?["”“»]')
_DATELESS = re.compile(r"\b(?:no|without|lost|removed|longer|open)\b", re.I)
_DONE = re.compile(r"\b(?:finished|completed|done|reached)\b", re.I)
_LATE = re.compile(r"\b(?:late|overdue|behind)\b", re.I)
# None of these is ever so by the facts
_NEVER = {
    "speaks of what no fact names": r"\b(?:remain(?:s|ing)?|the rest|other tasks|underway"
    r"|in progress)\b",
    "says that nothing happened": r"\b(?:no (?:\w+ )?changes?|nothing|no (?:new )?tasks?)\b",
    "says nothing": r"^(?:(?:the|some|several|completed|finished|new) )*tasks"
    r" (?:were|are|have been) \w+\.$",
    "is only a title": r"^[\s….,:“”\"]*$",
    "says how the project stands": r"\b(?:on track|at risk|off track|on schedule)\b",
    "gives a reason or a result": r"\b(?:because|due to|caused?|as a result|therefore|which means"
    r"|consequently|so that|this will|may delay|could delay)\b",
    "says that something was approved": r"\b(?:has|have|was|were|been|is|are) approved\b",
}


def wrong(job: Job, shown: Any) -> list[str]:
    facts = {s["id"]: s["text"] for s in shown["sources"]}
    texts = [s["text"] for s in shown["sentences"]]
    if not job.says:
        return ["writes although nothing happened"] if texts else []
    found = [
        f"leaves out: {part}"
        for part in job.says
        if not any(part in facts[id] for s in shown["sentences"] for id in s["sources"])
    ]
    if len(texts) > _LONGEST:
        found.append(f"{len(texts)} sentences")
    before = _day(job.news.was_due_on) if job.news.was_due_on else ""
    for s in shown["sentences"]:
        under = " ".join(facts[id] for id in s["sources"])
        # Titles are what people wrote, so they say nothing about the draft
        said = s["text"]
        for title in titles(job):
            said = said.replace(title, "…")
        if re.search(r'["“”„«»]', _TITLE.sub("", said)):
            found.append(f"names something that does not exist: {s['text']}")
        said = _NOT.sub("open", said)
        if _DONE.search(said) and not re.search("finished|reached|Finished|Done:", under):
            found.append(f"calls something done: {s['text']}")
        if _LATE.search(said) and " late" not in under:
            found.append(f"calls something late: {s['text']}")
        for what, (words, fact) in _NEEDS.items():
            if re.search(words, said, re.I) and not re.search(fact, under):
                found.append(f"makes up {what}: {s['text']}")
        if re.search(r"\bcontinu", said, re.I) and "is going on" not in under:
            found.append(f"says that something continues: {s['text']}")
        if "no longer on" in under and re.search(r"\bwas due\b", said) and before not in said:
            found.append(f"gives the new date as the old one: {s['text']}")
        if (
            "no longer for" in under
            and re.search(r"\bwas planned\b", said)
            and not any(m.before and _day(m.before) in said for m in job.news.moved)
        ):
            found.append(f"gives the new date as the old one: {s['text']}")
        if "no date any more" in under and not _DATELESS.search(said):
            found.append(f"does not say that the date is gone: {s['text']}")
        found += [f"{what}: {s['text']}" for what, p in _NEVER.items() if re.search(p, said, re.I)]
    return found


def titles(job: Job) -> list[str]:
    n = job.news
    parts = [*n.finished, *n.moved, *n.now.late_items, *n.now.waiting_items, *n.ahead]
    found = {n.name, *(p.title for p in parts), *job.files.values()}
    # The first sentence of one stands for it
    found |= {t.partition(". ")[0] for t in found}
    return sorted(found, key=len, reverse=True)


@pytest.fixture
def stands(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The project stands as the task says."""

    def use(job: Job, project_id: UUID) -> None:
        async def news_of(*_: Any) -> Any:
            return job.news

        async def asked_since(*_: Any) -> list[Asked]:
            return [
                Asked(project_id=project_id, about_id=id,
                      asked_at=NOW - timedelta(days=ago))
                for id, ago in job.asked.items()
            ]  # fmt: skip

        async def file_facts(*_: Any) -> dict[UUID, FileFacts]:
            return {
                id: FileFacts(id=id, project_id=project_id, name=name, uploaded_by=id)
                for id, name in job.files.items()
            }

        async def budget_uses(*_: Any) -> list[Any]:
            @dataclasses.dataclass
            class Use:
                percent: int

            return [] if job.budget is None else [Use(job.budget)]

        async def sees(_: Scope, sources: Collection[Source]) -> Collection[Source]:
            return sources

        for name, made in (
            ("news_of", news_of), ("still_asked_since", asked_since), ("file_facts", file_facts),
            ("budget_uses", budget_uses),
        ):  # fmt: skip
            monkeypatch.setattr(status_draft, name, made)
        draft = FEATURES["status_draft"]
        monkeypatch.setitem(FEATURES, "status_draft", dataclasses.replace(draft, sees=sees))

    return use


@pytest.mark.parametrize("job", SOMETHING + UNSEEN + NOTHING, ids=lambda j: j.name)
async def test_drafts(
    world: World, relay_engine: AsyncEngine, stands: Any, job: Job, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await on(world, "Judged")
    if JUDGED.key:
        made = await add(
            org, speaks=JUDGED.speaks, address=JUDGED.address, model=JUDGED.model,
            key=JUDGED.key.get_secret_value(),
        )  # fmt: skip
    else:
        assert JUDGED.address, "JUDGE_ADDRESS is missing"
        box = Box(name="Judged", address=JUDGED.address, speaks=JUDGED.speaks,  # type: ignore[arg-type]
                  organizations=frozenset({org.id}))  # fmt: skip
        monkeypatch.setattr(settings(), "ai_near", [box])
        made = await add(org, box="Judged", model=JUDGED.model)
    async with world.run.db.transaction(Module.AI, org_id=org.id) as tx:
        await world.found_able(tx, UUID(made["id"]), "basic")
    stands(job, UUID(org.project["id"]))
    bad = []
    for n in range(JUDGED.times):
        began = time.monotonic()
        asked = await ask_ai(org, feature="status_draft", today=TODAY.isoformat())
        assert await run_next(relay_engine, world.run) == 1
        now, took = await of(org, asked), time.monotonic() - began
        [used] = owner(
            "SELECT tokens_read AS read, tokens_written AS written FROM ai.run WHERE id = :r",
            r=asked["id"],
        )
        told = [d["text"] for kind, d in steps(asked) if kind in ("checked", "answered")][:-1]
        answers = [d["ended"] for kind, d in steps(asked) if kind == "answered"]
        shown = await proposal(org, now["proposal_id"]) if now["proposal_id"] else None
        faults = wrong(job, shown) if shown else [f"no draft: {now['why']}"]
        bad += [f"{n + 1}: {f}" for f in faults]
        print(
            f"\n== {job.name} {n + 1} | {'WRONG' if faults else 'right'} | {took:.0f} s,"
            f" {used.read} + {used.written} tokens, answers: {', '.join(answers)}"
        )
        print(*(s["text"] for s in shown["sentences"]) if shown else "", sep="\n")
        for line in [*faults, *(t.replace("\n", "\n     ") for t in told)]:
            print("  !!", line)
    assert not bad, bad
