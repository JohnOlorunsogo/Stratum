"""The format of OpenAI's chat completions, which most model boxes and many clouds speak too.

They differ in small ways. We send what the most of them take, and read what any of them send.
"""

import json
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, ValidationError

from core.ai.talk import (
    MOST_TOKENS,
    Answer,
    Call,
    Ended,
    Heard,
    ModelError,
    Place,
    Question,
    Results,
    Tokens,
    Turn,
    Why,
    past,
    schema,
)

_ENDED: dict[str | None, Ended] = {
    "stop": "done",
    "tool_calls": "tools",
    "length": "cut_off",
    "content_filter": "refused",
}
# What goes back to the model of its own turn. The thinking has two names; whoever sent it knows it
_KEPT = ("role", "content", "tool_calls", "reasoning", "reasoning_content")


class _Function(BaseModel):
    name: str
    arguments: str


class _Call(BaseModel):
    id: str = Field(min_length=1)
    function: _Function


class _Message(BaseModel):
    content: str | list[dict[str, Any]] | None = None
    refusal: str | None = None
    tool_calls: list[dict[str, Any]] | None = None


class _Choice(BaseModel):
    message: _Message
    finish_reason: str | None = None


class _Details(BaseModel):
    cached_tokens: int | None = Field(default=None, ge=0, le=MOST_TOKENS)


class _Usage(BaseModel):
    prompt_tokens: int = Field(ge=0, le=MOST_TOKENS)
    completion_tokens: int = Field(ge=0, le=MOST_TOKENS)
    prompt_tokens_details: _Details | None = None

    def counted(self) -> Tokens:
        known = self.prompt_tokens_details and self.prompt_tokens_details.cached_tokens
        return Tokens(self.prompt_tokens, self.completion_tokens, known or 0)


class _Reply(BaseModel):
    choices: list[_Choice] = Field(min_length=1)
    usage: _Usage | None = None


def _is_openai(address: str) -> bool:
    host = urlsplit(address).hostname or ""
    return host == "api.openai.com" or host.endswith((".api.openai.com", ".openai.azure.com"))


def _turns(turn: Turn) -> list[dict[str, Any]]:
    if isinstance(turn, Answer):
        return [past(turn)]
    if isinstance(turn, Results):
        # This format has no word for a failure
        return [
            {
                "role": "tool", "tool_call_id": r.call,
                "content": f"Error: {r.text}" if r.failed else r.text,
            }
            for r in turn.of
        ]  # fmt: skip
    if not turn.pictures:
        return [{"role": "user", "content": turn.text}]
    pictures = [
        {"type": "image_url", "image_url": {"url": f"data:{p.kind};base64,{p.base64}"}}
        for p in turn.pictures
    ]
    return [{"role": "user", "content": [*pictures, {"type": "text", "text": turn.text}]}]


def write(at: Place, q: Question) -> tuple[str, dict[str, str], dict[str, Any]]:
    headers = {"authorization": f"Bearer {at.key}"} if at.key else {}
    body: dict[str, Any] = {
        "model": at.model,
        "messages": [
            {"role": "system", "content": q.rules}, *(m for t in q.turns for m in _turns(t))
        ],
    }  # fmt: skip
    if _is_openai(at.address):
        # Its thinking models refuse the old name, which is the only one that some others know
        body |= {"max_completion_tokens": q.most, "store": False}
    else:
        body["max_tokens"] = q.most
    if q.tools:
        body["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": t.name, "description": t.about, "parameters": schema(t.takes)
                },
            }
            for t in q.tools
        ]  # fmt: skip
    if q.shape:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "answer", "strict": True, "schema": schema(q.shape)},
        }
        if at.near and not at.thinks:
            # A box holds a model to the shape from its first word on. One that would rather think
            # first then often runs off into nonsense until it is cut off
            body["reasoning_effort"] = "none"
            # Nor does it need the room for that. One that runs off all the same is stopped while
            # there is still time to ask again
            body["max_tokens"] = q.most // 3
    return "/chat/completions", headers, body


def _calls(raw: list[dict[str, Any]]) -> tuple[Call, ...] | None:
    """None when one of them makes no sense. Small models write arguments that are no JSON."""
    try:
        read = [_Call.model_validate(c) for c in raw]
        made = [Call(c.id, c.function.name, json.loads(c.function.arguments)) for c in read]
    except ValueError, RecursionError:
        return None
    return tuple(made) if all(isinstance(c.arguments, dict) for c in made) else None


def read(found: dict[str, Any], q: Question) -> Heard:
    try:
        reply = _Reply.model_validate(found)
    except ValidationError:
        # Not `from` it: that would carry what the model wrote into the logs
        raise ModelError("odd") from None
    message, raw = reply.choices[0].message, found["choices"][0]["message"]
    text = message.content or ""
    if isinstance(text, list):
        text = "".join(str(p.get("text", "")) for p in text if p.get("type") == "text")
    ended = _ENDED.get(reply.choices[0].finish_reason, "misshapen")
    calls: tuple[Call, ...] = ()
    if message.refusal:
        ended = "refused"
    elif message.tool_calls and ended in ("done", "tools"):
        # Some boxes say "stop" although they wait for a tool
        read_calls = _calls(message.tool_calls)
        ended, calls = ("tools", read_calls) if read_calls else ("misshapen", ())
    elif ended == "tools":
        ended = "misshapen"
    return Heard(
        ended,
        reply.usage.counted() if reply.usage else None,
        text,
        calls,
        {"role": "assistant", "content": None}
        | {k: raw[k] for k in _KEPT if raw.get(k) is not None},
    )


def fault(status: int, error: dict[str, Any]) -> Why | None:
    """What this format says in its own way. The rest is plain HTTP."""
    code = str(error.get("code"))
    if (
        error.get("type") == "insufficient_quota"
        or code in ("insufficient_quota", "credit_balance_exhausted")
        or code.endswith(("_spend_limit_exceeded", "_usage_limit_exceeded"))
    ):
        return "money"
    return None
