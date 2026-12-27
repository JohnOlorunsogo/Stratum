"""Finding texts by the words in them. The words themselves are kept by the database (`kit.words_of`
and `kit.sought`): any language, without case and accents, and the last one may be unfinished."""

import re
import unicodedata
from typing import Annotated

from fastapi import Query
from pydantic import AfterValidator

_WORD = re.compile(r"[^\W_]+")
LENGTH = 160


def _enough(typed: str) -> str:
    # One letter begins a word in nearly every text
    if len("".join(_WORD.findall(typed))) < 2:
        raise ValueError("needs at least two letters or digits")
    return typed


Sought = Annotated[
    str, Query(max_length=200, description="Words, the last of which may be unfinished"),
    AfterValidator(_enough),
]  # fmt: skip


def _fold(said: str) -> tuple[str, list[int]]:
    """Without case and accents, and where each letter of that came from."""
    out, at = [], []
    for i, c in enumerate(said):
        for d in unicodedata.normalize("NFKD", c).casefold():
            if not unicodedata.combining(d):
                out.append(d)
                at.append(i)
    return "".join(out), at


def excerpt(said: str, typed: str) -> str | None:
    """The part of a text around the first of the words. Nothing when none of them is in it."""
    said = " ".join(said.split())
    folded, at = _fold(said)
    words = [re.escape(w) for w in _WORD.findall(_fold(typed)[0])]
    if not words or not (found := re.search(rf"(?<![^\W_])(?:{'|'.join(words)})", folded)):
        return None
    if len(said) <= LENGTH:
        return said
    # A little of what comes before it, from the beginning of a word
    start = max(0, min(at[found.start()] - LENGTH // 4, len(said) - LENGTH))
    if start:
        start = said.find(" ", start, at[found.start()] + 1) + 1 or at[found.start()]
    end = len(said)
    if end - start > LENGTH:
        end = said.rfind(" ", start + LENGTH // 2, start + LENGTH)
        end = end if end > 0 else start + LENGTH
    return ("… " if start else "") + said[start:end] + (" …" if end < len(said) else "")


def beginning(said: str) -> str:
    said = " ".join(said.split())
    return said if len(said) <= LENGTH else said[:LENGTH].rstrip() + " …"
