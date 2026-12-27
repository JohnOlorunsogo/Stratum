"""How often something may happen. Counts live in Valkey and are shared by every process.

If Valkey is down, each process counts by itself: looser, but guessing passwords stays slow.
"""

import hashlib
import time
from dataclasses import dataclass

import valkey.asyncio as valkey
from valkey.exceptions import ValkeyError

from core.kit.config import settings
from core.kit.errors import Problem
from core.kit.logs import log


@dataclass(frozen=True)
class Rule:
    name: str
    limit: int
    seconds: int


@dataclass(frozen=True)
class Left:
    limit: int
    remaining: int
    reset: int

    @property
    def headers(self) -> dict[str, str]:
        return {
            "RateLimit-Limit": str(self.limit),
            "RateLimit-Remaining": str(max(0, self.remaining)),
            "RateLimit-Reset": str(self.reset),
        }


PERSON = Rule("person", settings().requests_a_minute, 60)
ORGANIZATION = Rule("organization", 3000, 60)
# Requests that change or read thousands of records at once
HEAVY = Rule("heavy", 60, 60)


class Limits:
    def __init__(self, url: str) -> None:
        self._valkey = valkey.Valkey.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
        self._local: dict[str, int] = {}
        self._down_until = 0.0

    async def close(self) -> None:
        await self._valkey.aclose()

    async def _count(self, key: str, seconds: int, amount: int) -> int:
        if time.monotonic() >= self._down_until:
            try:
                async with self._valkey.pipeline(transaction=True) as p:
                    p.incrby(key, amount)
                    p.expire(key, seconds, nx=True)
                    count: int = (await p.execute())[0]
                return count
            except ValkeyError, OSError:
                # Do not make every request wait for a server that is down
                self._down_until = time.monotonic() + 5
                log.warning("limits are counted per process: Valkey does not answer")
        if len(self._local) > 50_000:
            self._local.clear()
        self._local[key] = self._local.get(key, 0) + amount
        return self._local[key]

    async def _use(self, rule: Rule, who: str, amount: int) -> Left:
        window = int(time.time()) // rule.seconds
        # Hashed, so emails and addresses are not left lying in Valkey
        digest = hashlib.sha256(who.encode()).hexdigest()[:32]
        count = await self._count(f"limit:{rule.name}:{digest}:{window}", rule.seconds, amount)
        reset = (window + 1) * rule.seconds - int(time.time())
        return Left(rule.limit, rule.limit - count, reset)

    async def hit(self, rule: Rule, who: str) -> Left:
        """Count one, and refuse when it is one too many."""
        left = await self._use(rule, who, 1)
        if left.remaining < 0:
            raise too_many(left)
        return left

    async def count(self, rule: Rule, who: str) -> int:
        """Count one and say how many that makes, without refusing."""
        return rule.limit - (await self._use(rule, who, 1)).remaining

    async def check(self, rule: Rule, who: str) -> None:
        """Refuse if the limit is already used up, without counting."""
        left = await self._use(rule, who, 0)
        if left.remaining <= 0:
            raise too_many(left)


def too_many(left: Left) -> Problem:
    return Problem(
        429,
        "too_many_requests",
        "Too many attempts. Wait a little, then try again",
        headers={"Retry-After": str(left.reset)},
        retry_after=left.reset,
    )
