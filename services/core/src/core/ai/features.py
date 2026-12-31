"""What something is that people can ask of AI. How a request goes is the same for all. Those there
are stand in core/ai/offer.py.

A feature reads and prepares. None of its parts may change anything but what AI itself keeps.
"""

from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from core.ai.facts import Fact, Source, ensure_checked
from core.ai.probes import Level
from core.ai.talk import Tool
from core.identity.public import OrgContext
from core.kit.runtime import Runtime


@dataclass
class Scope:
    """What a request may look at. It is set when the work begins, and nothing that a model writes
    can make it wider: tools get it from us, beside the arguments."""

    run: Runtime
    # Who asked, with the role they have now
    org: OrgContext
    project_id: UUID
    # The day it is where the asker is
    today: date


@dataclass(frozen=True)
class Lookup:
    """A tool. It finds what the asker may see within the scope. Nothing, or `not_found`, is the
    answer for all else."""

    tool: Tool
    find: Callable[[Scope, Any], Awaitable[Sequence[Fact]]]


@dataclass(frozen=True)
class Brief:
    """What a model begins with. The task is ours; what people wrote is only in the facts."""

    task: str
    facts: Sequence[Fact]
    # The answer, where our own code knows it: then no model is asked. An empty one, for example,
    # because nothing happened
    known: BaseModel | None = None


@dataclass(frozen=True)
class Feature:
    name: str
    needs: Level
    rules: str
    # Raises a `Problem` unless this person may do there what the feature prepares
    may: Callable[[Runtime, OrgContext, UUID], Awaitable[None]]
    prepare: Callable[[Scope], Awaitable[Brief]]
    # Which of these the asker may see now, within the scope. Asked before a draft is kept, and
    # each time it is opened
    sees: Callable[[Scope, Collection[Source]], Awaitable[Collection[Source]]]
    # Only made of `Sentence`
    shape: type[BaseModel]
    # How much one answer may be, and all of them together with what was read
    answer_tokens: int
    all_tokens: int
    lookups: tuple[Lookup, ...] = ()

    def __post_init__(self) -> None:
        ensure_checked(self.shape)
