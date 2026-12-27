"""The one place that answers "may this person do that?".

When the engine is unreachable, reads continue for up to 60 seconds from recent answers and
changes are refused. Nothing is ever allowed that cannot be checked.
"""

import asyncio
import json
import time
from collections import OrderedDict
from collections.abc import Iterable, Sequence
from typing import Any, NamedTuple
from uuid import UUID

import httpx

from core.kit.authz_model import MODEL
from core.kit.errors import Problem, not_found
from core.kit.logs import log
from core.kit.measures import UNCHECKED

STALE_SECONDS = 60
# After so many failures in a row it gets one question in so many seconds. Otherwise every request
# would wait for an answer that does not come, and those that need none would wait behind them
_GIVES_UP_AFTER, _LEFT_ALONE = 5, 1.0
_BATCH = 50  # the most the engine takes in one call


class Grant(NamedTuple):
    user: str
    relation: str
    object: str


class EngineBusy(httpx.TransportError):
    """It answered, but not about our question. Worth trying again, like no answer at all."""


class AuthzUnavailable(Problem):
    def __init__(self) -> None:
        super().__init__(
            503,
            "permissions_unavailable",
            "Permissions cannot be checked right now. Try again shortly",
            headers={"Retry-After": "5"},
        )


class Authz:
    def __init__(self, url: str, store: str, key: str = "") -> None:
        self._http = httpx.AsyncClient(
            base_url=url,
            headers={"Authorization": f"Bearer {key}"} if key else None,
            timeout=httpx.Timeout(1.0, connect=0.5),
            transport=httpx.AsyncHTTPTransport(retries=1),
        )
        self._store_name = store
        self._path = ""
        self._model = ""
        self._failures, self._try_at = 0, 0.0
        self._recent: OrderedDict[tuple[str, str, str], tuple[float, bool]] = OrderedDict()

    async def start(self) -> None:
        """Find or create the store, and publish the model when it has changed."""
        token, store_id = "", None
        while store_id is None:
            page = await self._call(
                "GET", "/stores", params={"page_size": 100, "continuation_token": token}
            )
            store_id = next(
                (s["id"] for s in page["stores"] if s["name"] == self._store_name), None
            )
            token = page.get("continuation_token", "")
            if not token:
                break
        if store_id is None:
            store_id = (await self._call("POST", "/stores", json={"name": self._store_name}))["id"]
        self._path = f"/stores/{store_id}"
        latest = (
            await self._call("GET", f"{self._path}/authorization-models", params={"page_size": 1})
        )["authorization_models"]
        if latest and _shape(latest[0]) == _shape(MODEL):
            self._model = latest[0]["id"]
        else:
            created = await self._call("POST", f"{self._path}/authorization-models", json=MODEL)
            self._model = created["authorization_model_id"]
            log.info("permission model published", extra={"model": self._model})

    async def close(self) -> None:
        await self._http.aclose()

    async def _call(self, method: str, path: str, **kw: Any) -> Any:
        now = time.monotonic()
        if self._failures >= _GIVES_UP_AFTER:
            if now < self._try_at:
                raise EngineBusy("the permission engine is left alone for a moment")
            # This one finds out for all others, who are not kept waiting meanwhile
            self._try_at = now + _LEFT_ALONE
        try:
            response = await self._http.request(method, path, **kw)
            if response.is_server_error:
                raise EngineBusy(f"permission engine answered {response.status_code}")
        except httpx.TransportError:
            self._failures += 1
            UNCHECKED.inc()
            self._try_at = time.monotonic() + _LEFT_ALONE
            raise
        self._failures = 0
        if response.status_code in (409, 429):
            raise EngineBusy(f"permission engine answered {response.status_code}")
        if response.is_client_error:
            log.error("permission engine refused a call", extra={"answer": response.text[:500]})
        response.raise_for_status()
        return response.json()

    async def _ask(self, user: UUID, action: str, obj: str) -> bool:
        answer = await self._call(
            "POST",
            f"{self._path}/check",
            json={
                "tuple_key": {"user": f"user:{user}", "relation": action, "object": obj},
                "authorization_model_id": self._model,
            },
        )
        return bool(answer.get("allowed", False))

    async def allowed(self, user: UUID, action: str, obj: str, *, change: bool) -> bool:
        key = (str(user), action, obj)
        try:
            answer = await self._ask(user, action, obj)
        except httpx.HTTPError as e:
            known = self._recent.get(key)
            if change or known is None or time.monotonic() - known[0] > STALE_SECONDS:
                log.error("permission check failed", extra={"action": action}, exc_info=e)
                raise AuthzUnavailable from e
            return known[1]
        self._recent[key] = (time.monotonic(), answer)
        self._recent.move_to_end(key)
        if len(self._recent) > 50_000:
            self._recent.popitem(last=False)
        return answer

    async def require_read(self, user: UUID, action: str, obj: str) -> None:
        if not await self.allowed(user, action, obj, change=False):
            raise not_found()

    async def require_change(self, user: UUID, action: str, obj: str, *, visible: str) -> None:
        """Refuse with 403 only when the person can already see the record through `visible`."""
        if await self.allowed(user, action, obj, change=True):
            return
        if await self.allowed(user, visible, obj, change=False):
            raise Problem(403, "not_allowed", "Your role does not allow this")
        raise not_found()

    async def which(self, user: UUID, action: str, objects: Sequence[str]) -> set[str]:
        """Those of the objects on which the person may do this. For lists, not for changes."""
        asked = [objects[i : i + _BATCH] for i in range(0, len(objects), _BATCH)]
        try:
            answers = await asyncio.gather(*(self._ask_many(user, action, part) for part in asked))
        except httpx.HTTPError as e:
            raise AuthzUnavailable from e
        return set().union(*answers)

    async def _ask_many(self, user: UUID, action: str, objects: Sequence[str]) -> set[str]:
        answer = await self._call(
            "POST",
            f"{self._path}/batch-check",
            json={
                "checks": [
                    {
                        "tuple_key": {"user": f"user:{user}", "relation": action, "object": obj},
                        "correlation_id": str(n),
                    }
                    for n, obj in enumerate(objects)
                ],
                "authorization_model_id": self._model,
            },
        )
        # An answer that is missing or an error counts as no
        return {
            obj
            for n, obj in enumerate(objects)
            if answer["result"].get(str(n), {}).get("allowed", False)
        }

    async def held_by(self, user: str, kind: str) -> set[str]:
        """Objects of one kind on which `user`, or a team as `team:1#member`, was given a role."""
        found: set[str] = set()
        token = ""
        while True:
            page = await self._call(
                "POST",
                f"{self._path}/read",
                json={
                    "tuple_key": {"user": user, "object": f"{kind}:"},
                    "page_size": 100,
                    "continuation_token": token,
                    "consistency": "HIGHER_CONSISTENCY",
                },
            )
            found |= {t["key"]["object"] for t in page["tuples"]}
            token = page.get("continuation_token", "")
            if not token:
                return found

    async def set_grants(self, *, add: Iterable[Grant], remove: Iterable[Grant]) -> None:
        """Make these grants present and those absent. Safe to repeat."""
        body: dict[str, Any] = {"authorization_model_id": self._model}
        if adds := [g._asdict() for g in add]:
            body["writes"] = {"tuple_keys": adds, "on_duplicate": "ignore"}
        if removes := [g._asdict() for g in remove]:
            body["deletes"] = {"tuple_keys": removes, "on_missing": "ignore"}
        if adds or removes:
            await self._call("POST", f"{self._path}/write", json=body)

    async def replace_grants(
        self, obj: str, wanted: Iterable[Grant], *, user: str | None = None
    ) -> None:
        """Make the engine match the database for one object, or one user on it. Because it works
        from the full current state, running it late or twice still ends in the right place."""
        found: set[Grant] = set()
        key = {"object": obj} | ({"user": user} if user else {})
        token = ""
        while True:
            page = await self._call(
                "POST",
                f"{self._path}/read",
                json={
                    "tuple_key": key,
                    "page_size": 100,
                    "continuation_token": token,
                    "consistency": "HIGHER_CONSISTENCY",
                },
            )
            found |= {Grant(**_plain(t["key"])) for t in page["tuples"]}
            token = page.get("continuation_token", "")
            if not token:
                break
        want = set(wanted)
        changes = [(g, True) for g in sorted(want - found)]
        changes += [(g, False) for g in sorted(found - want)]
        # Removals go first, so a failure part way leaves less access, not more
        changes.sort(key=lambda c: c[1])
        for i in range(0, len(changes), 100):
            part = changes[i : i + 100]
            await self.set_grants(
                add=[g for g, add in part if add], remove=[g for g, add in part if not add]
            )


def _plain(key: dict[str, Any]) -> dict[str, str]:
    return {k: key[k] for k in ("user", "relation", "object")}


def _shape(model: dict[str, Any]) -> str:
    """The meaning of a model, without the empty defaults the server adds."""

    def clean(x: Any) -> Any:
        if isinstance(x, dict):
            kept = {k: clean(v) for k, v in x.items() if k != "id"}
            return {k: v for k, v in kept.items() if v not in (None, "", [], {}) or k == "this"}
        return [clean(v) for v in x] if isinstance(x, list) else x

    types = {t["type"]: clean(t) for t in model["type_definitions"]}
    return json.dumps(types, sort_keys=True)
