"""What we say to a model and what it says back, whichever format it speaks.

A conversation is only ever added to. An answer keeps what the model sent, and exactly that goes
back to it with the next question: some models refuse a past that was edited.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

# No call can use more. A server that says so is not to be believed
MOST_TOKENS = 10_000_000

type Speaks = Literal["anthropic", "openai"]
type Ended = Literal[
    "done",
    # It waits for what the tools say
    "tools",
    # None of these is used, whatever came with it: cut off, declined, or not what we asked for
    "cut_off",
    "refused",
    "misshapen",
]
type Why = Literal[
    "off",  # AI is off in this organization
    "limit",  # The organization's own, for this month
    "gone",  # The connection was removed, or its box is no longer offered
    "address",  # Leads somewhere we do not go, or elsewhere
    "key",
    "model",  # No such model, or no such page
    "money",
    "busy",
    "question",  # It does not take what we asked: too long, or something it cannot do
    "slow",
    "down",
    "odd",  # What came back is no answer in this format
]


class ModelError(Exception):
    """No answer. It never holds what the other side wrote: that may repeat what we sent."""

    def __init__(self, why: Why, *, status: int | None = None, wait: int | None = None) -> None:
        super().__init__(why if status is None else f"{why} ({status})")
        # `wait`: in how many seconds they say to come back
        self.why, self.status, self.wait = why, status, wait


@dataclass(frozen=True)
class Place:
    """Where a model is, and what opens it."""

    speaks: Speaks
    address: str
    model: str
    # Written down by whoever runs the server, so it may lead into our own network
    near: bool = False
    # Never told not to think, because it does not know how to be
    thinks: bool = False
    key: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Tool:
    name: str
    about: str
    takes: type[BaseModel]


@dataclass(frozen=True)
class Picture:
    kind: Literal["image/png", "image/jpeg", "image/webp"]
    base64: str = field(repr=False)


@dataclass(frozen=True)
class Said:
    """From us."""

    text: str
    pictures: tuple[Picture, ...] = ()


@dataclass(frozen=True)
class Call:
    id: str
    name: str
    # As the model wrote them. Whoever runs the tool checks them against what it takes
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Result:
    call: str
    text: str
    failed: bool = False


@dataclass(frozen=True)
class Results:
    """What the tools said, one for each call and in one turn."""

    of: tuple[Result, ...]


@dataclass(frozen=True)
class Tokens:
    read: int
    written: int
    # Of those read, how many it still knew and so cost less
    known: int = 0


@dataclass(frozen=True)
class Answer:
    ended: Ended
    # None when it does not say. Counts also when the answer is not used: it was paid for
    tokens: Tokens | None
    text: str = ""
    calls: tuple[Call, ...] = ()
    shaped: BaseModel | None = None
    # What goes back to it. None: this answer cannot be built on
    turn: dict[str, Any] | None = field(default=None, repr=False)
    # Whether it had written anything of an answer. Not so when it was cut off while it thought
    begun: bool = True

    @property
    def usable(self) -> bool:
        return self.ended in ("done", "tools")


type Turn = Said | Answer | Results


@dataclass(frozen=True)
class Question:
    rules: str
    turns: Sequence[Turn]
    # How much it may write, with what it thinks
    most: int
    tools: tuple[Tool, ...] = ()
    shape: type[BaseModel] | None = None


@dataclass(frozen=True)
class Heard:
    """What an adapter made of a reply, before it is decided whether to use it."""

    ended: Ended
    tokens: Tokens | None
    text: str
    calls: tuple[Call, ...]
    turn: dict[str, Any]


def past(answer: Answer) -> dict[str, Any]:
    if answer.turn is None:
        raise ValueError("an answer that was not used cannot be built on")
    return answer.turn


def decide(heard: Heard, shape: type[BaseModel] | None) -> Answer:
    """The one place that says whether an answer may be used."""
    ended, shaped = heard.ended, None
    if ended == "done" and shape:
        try:
            shaped = shape.model_validate_json(heard.text)
        except ValidationError:
            ended = "misshapen"
    if ended not in ("done", "tools"):
        # Nothing of it is handed on, so nobody can use it by mistake
        return Answer(ended, heard.tokens, begun=bool(heard.text.strip()))
    return Answer(ended, heard.tokens, heard.text, heard.calls, shaped, heard.turn)


# --- shapes -------------------------------------------------------------------

# Both formats refuse some of these. We check them ourselves when the answer is there
_OURS_TO_CHECK = {
    "title", "default", "examples", "pattern", "minLength", "maxLength", "minimum", "maximum",
    "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minItems", "maxItems", "uniqueItems",
    "discriminator",
}  # fmt: skip


def schema(of: type[BaseModel]) -> dict[str, Any]:
    """The part of a model's schema that both formats take: every field asked for, no others."""
    made = _plain(of.model_json_schema())
    assert isinstance(made, dict)  # noqa: S101
    return made


def _plain(node: Any) -> Any:
    if isinstance(node, list):
        return [_plain(n) for n in node]
    if not isinstance(node, dict):
        return node
    found: dict[str, Any] = {}
    for name, value in node.items():
        if name in ("properties", "$defs"):
            # Names of our own, which may well be "title"
            found[name] = {k: _plain(v) for k, v in value.items()}
        elif name in ("enum", "const", "required"):
            found[name] = value
        elif name == "oneOf":
            found["anyOf"] = _plain(value)
        elif name not in _OURS_TO_CHECK:
            found[name] = _plain(value)
    if found.get("type") == "object":
        if "properties" not in found and node.get("additionalProperties"):
            # It would come back empty, without a word
            raise TypeError("a shape cannot hold free keys: use a list of pairs")
        found.setdefault("properties", {})
        found["required"] = list(found["properties"])
        found["additionalProperties"] = False
    return found
