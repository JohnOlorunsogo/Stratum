"""What people can ask of AI. Each is one `Feature`; how a request goes is the same for all.

A feature reads and prepares. None of its parts may change anything but what AI itself keeps.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import BaseModel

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


@dataclass(frozen=True)
class Lookup:
    """A tool. It finds what the asker may see within the scope, or raises `not_found`."""

    tool: Tool
    find: Callable[[Scope, Any], Awaitable[str]]


@dataclass(frozen=True)
class Feature:
    name: str
    needs: Level
    rules: str
    # Raises a `Problem` unless this person may do there what the feature prepares
    may: Callable[[Runtime, OrgContext, UUID], Awaitable[None]]
    # The facts to begin with, and what to do with them
    prepare: Callable[[Scope], Awaitable[str]]
    shape: type[BaseModel]
    # How much one answer may be, and all of them together with what was read
    answer_tokens: int
    all_tokens: int
    lookups: tuple[Lookup, ...] = ()


# By name. Empty: none is open yet
FEATURES: dict[str, Feature] = {}
