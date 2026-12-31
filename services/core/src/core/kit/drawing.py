"""Has a document drawn as pictures by a process of its own: see draw.py."""

import json
from typing import Literal

from core.kit.apart import Failed, ask


class Undrawable(Exception):
    pass


async def draw(
    how: Literal["pdf", "picture", "face"], raw: bytes, *, seconds: float
) -> list[tuple[bytes, int, int]]:
    """Each picture with its width and height."""
    try:
        out = await ask("draw", how, raw, seconds=seconds)
    except Failed as e:
        raise Undrawable(str(e)) from e
    first, _, rest = out.partition(b"\n")
    pages, at = [], 0
    for size in json.loads(first):
        pages.append((rest[at : at + size["bytes"]], size["width"], size["height"]))
        at += size["bytes"]
    if not pages:
        raise Undrawable("it has no pages")
    return pages
