"""Passwords: long, not guessable, and never enough on their own."""

import asyncio
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from core.identity.lists import words
from core.kit.errors import Problem

SHORTEST = 15
_hasher = PasswordHasher()
# Checked when there is no account, so the reply takes as long as for a real one
_NOBODY = _hasher.hash(secrets.token_hex(16))

# What common passwords are made of. Take these out and see what is left.
_COMMON = words("common_words.txt")
_PARTS = re.compile("|".join(sorted(map(re.escape, _COMMON), key=len, reverse=True)))
_LEFT = 6


def _left_over(password: str, personal: list[str]) -> str:
    """The password without common words, personal words, repeats and runs such as 1234."""
    rest = password.casefold()
    for word in personal:
        rest = rest.replace(word, " ")
    rest = _PARTS.sub(" ", rest)
    kept, before = "", " "
    for c in rest:
        if c.isspace() or before.isspace() or abs(ord(c) - ord(before)) > 1:
            kept += c
        before = c
    # A short piece written several times counts once
    kept = re.sub(r"(.{1,8}?)\1+", r"\1", kept)
    return "".join(kept.split())


def check(password: str, *, email: str, name: str) -> None:
    if len(password) < SHORTEST:
        raise Problem(422, "password_short", f"Use at least {SHORTEST} characters")
    personal = [w for w in re.split(r"[^\w]+", f"{email} {name}".casefold()) if len(w) > 2]
    left = _left_over(password, personal)
    if len(left) < _LEFT or len(set(left)) < 4:
        raise Problem(422, "password_common", "This password is easy to guess. Try four or more"
                      " unrelated words")  # fmt: skip


async def make(password: str) -> str:
    return await asyncio.to_thread(_hasher.hash, password)


async def matches(stored: str | None, password: str) -> bool:
    try:
        await asyncio.to_thread(_hasher.verify, stored or _NOBODY, password)
    except VerificationError, InvalidHashError:
        return False
    return stored is not None
