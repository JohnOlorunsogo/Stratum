"""Has the text of a document read by a process of its own: see read.py."""

from typing import Literal

from pydantic import BaseModel

from core.kit.apart import Failed, ask
from core.kit.read import MOST_PAGES

__all__ = ["MOST_PAGES", "Found", "read"]


class Found(BaseModel):
    state: Literal["read", "no_text", "not_text", "locked", "broken"]
    pages: list[str] = []
    # It goes on after these
    more: bool = False


async def read(how: Literal["pdf", "text"], raw: bytes, *, seconds: float) -> Found:
    try:
        return Found.model_validate_json(await ask("read", how, raw, seconds=seconds))
    except Failed:
        # It used up its time or memory, or brought the library down. It would again
        return Found(state="broken")
