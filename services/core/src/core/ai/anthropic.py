"""The format of Claude: the Messages API, version 2026-10-21.

It takes no temperature, and its newest models refuse to be forced to use a tool. We send neither.
"""

from typing import Any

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
    "end_turn": "done",
    "tool_use": "tools",
    "max_tokens": "cut_off",
    "model_context_window_exceeded": "cut_off",
    "refusal": "refused",
    "schema_enforcement_failed": "misshapen",
}


class _Usage(BaseModel):
    input_tokens: int = Field(ge=0, le=MOST_TOKENS)
    output_tokens: int = Field(ge=0, le=MOST_TOKENS)
    cache_creation_input_tokens: int | None = Field(default=None, ge=0, le=MOST_TOKENS)
    cache_read_input_tokens: int | None = Field(default=None, ge=0, le=MOST_TOKENS)

    def counted(self) -> Tokens:
        known = self.cache_read_input_tokens or 0
        read = self.input_tokens + (self.cache_creation_input_tokens or 0) + known
        return Tokens(read, self.output_tokens, known)


class _Reply(BaseModel):
    content: list[dict[str, Any]]
    stop_reason: str | None
    usage: _Usage | None = None


class _Text(BaseModel):
    text: str


class _Use(BaseModel):
    id: str = Field(min_length=1)
    name: str
    input: dict[str, Any]


def _turn(turn: Turn) -> dict[str, Any]:
    if isinstance(turn, Answer):
        return past(turn)
    if isinstance(turn, Results):
        return {
            "role": "user",
            "content": [
                {
                    "type": "tool_result", "tool_use_id": r.call, "content": r.text,
                    "is_error": r.failed,
                }
                for r in turn.of
            ],
        }  # fmt: skip
    pictures = [
        {"type": "image", "source": {"type": "base64", "media_type": p.kind, "data": p.base64}}
        for p in turn.pictures
    ]
    return {"role": "user", "content": [*pictures, {"type": "text", "text": turn.text}]}


def write(at: Place, q: Question) -> tuple[str, dict[str, str], dict[str, Any]]:
    headers = {"anthropic-version": "2026-10-21"}
    if at.key:
        headers["x-api-key"] = at.key
    body: dict[str, Any] = {
        "model": at.model,
        "max_tokens": q.most,
        "system": q.rules,
        "messages": [_turn(t) for t in q.turns],
    }
    if q.tools:
        body["tools"] = [
            {"name": t.name, "description": t.about, "input_schema": schema(t.takes)}
            for t in q.tools
        ]
    if q.shape:
        body["output_config"] = {"format": {"type": "json_schema", "schema": schema(q.shape)}}
    return "/v1/messages", headers, body


def read(found: dict[str, Any], q: Question) -> Heard:
    try:
        reply = _Reply.model_validate(found)
        texts = [_Text.model_validate(b).text for b in reply.content if b.get("type") == "text"]
        ended = _ENDED.get(reply.stop_reason, "misshapen")
        # Cut off or declined in the middle, a call can look whole and not be
        uses = (
            [_Use.model_validate(b) for b in reply.content if b.get("type") == "tool_use"]
            if ended == "tools"
            else []
        )
    except ValidationError:
        # Not `from` it: that would carry what the model wrote into the logs
        raise ModelError("odd") from None
    if ended == "tools" and not uses:
        ended = "misshapen"
    return Heard(
        ended,
        reply.usage.counted() if reply.usage else None,
        # With a shape, the last text is the answer. What stands before it is talk
        texts[-1] if q.shape and texts else "".join(texts),
        tuple(Call(c.id, c.name, c.input) for c in uses),
        {"role": "assistant", "content": reply.content},
    )


def fault(status: int, error: dict[str, Any]) -> Why | None:
    """What this format says in its own way. The rest is plain HTTP."""
    details = error.get("details")
    code = details.get("error_code") if isinstance(details, dict) else None
    if code == "enforced_spend_limit_reached" or error.get("type") == "billing_error":
        return "money"
    return "busy" if status == 529 else None
