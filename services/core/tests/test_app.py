"""What the API as a whole promises, whichever endpoint is called."""

import asyncio
from collections import Counter
from typing import Any

import httpx
import pytest
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import REGISTRY, generate_latest
from sqlalchemy.ext.asyncio import AsyncEngine

from core.app import _without_codes, create_app
from core.kit import guard, measures
from core.kit.config import settings
from core.kit.logs import log
from core.kit.pulse import Pulse
from tests.world import World


def test_sign_in_codes_stay_out_of_traces() -> None:
    path = "/v1/auth/callback/google"
    with TracerProvider().get_tracer("t").start_as_current_span("s") as span:
        span.set_attributes({"http.url": f"http://x{path}?code=SECRET", "http.target": path})
        _without_codes(span, {"type": "http", "path": path})
        assert "SECRET" not in str(span.attributes)  # type: ignore[attr-defined]


def test_it_does_not_start_hosted_without_knowing_its_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    monkeypatch.setattr(settings(), "env", "production")
    with pytest.raises(RuntimeError, match="FORWARDED_ALLOW_IPS"):
        create_app()


def test_every_endpoint_has_a_name_of_its_own() -> None:
    """Plans allow changes by these names, so two with the same would be allowed together."""
    names = Counter(
        about["operationId"]
        for path in create_app().openapi()["paths"].values()
        for about in path.values()
        if "operationId" in about
    )
    assert [n for n, times in names.items() if times > 1] == []


async def test_a_slow_request_is_named_without_what_was_asked(
    world: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(guard, "SLOW", 0)
    monkeypatch.setattr(log, "propagate", True)
    r = await world.a.owner.http.get(f"{world.a.path}/search/tasks?q=secret")
    assert r.status_code == 200
    [line] = [x for x in caplog.records if x.message == "slow request"]
    assert vars(line)["route"] == "/search/tasks"


def counted(route: str, outcome: str) -> float:
    labels = {"method": "GET", "route": route, "outcome": outcome}
    return REGISTRY.get_sample_value("stratum_request_seconds_count", labels) or 0


async def test_requests_are_counted_by_kind_and_never_by_name(world: World) -> None:
    before = counted("/projects/{project_id}", "done"), counted("/projects/{project_id}", "refused")
    for org in (world.a, world.b):
        await world.a.owner.http.get(f"{org.path}/projects/{org.project['id']}")
    after = counted("/projects/{project_id}", "done"), counted("/projects/{project_id}", "refused")
    assert (after[0] - before[0], after[1] - before[1]) == (1, 1)
    said = generate_latest().decode()
    assert str(world.a.id) not in said
    assert world.a.project["id"] not in said


async def test_a_crash_counts_as_a_failure(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    async def crash(*_: object) -> None:
        raise RuntimeError

    monkeypatch.setattr("core.work.projects.get", crash)
    before = counted("/projects/{project_id}", "failed")
    r = await world.a.owner.http.get(f"{world.a.path}/projects/{world.a.project['id']}")
    assert r.status_code == 500
    assert counted("/projects/{project_id}", "failed") == before + 1


async def test_background_says_how_it_is(world: World, relay_engine: AsyncEngine) -> None:
    pulse = Pulse(relay_engine)
    await pulse.ran("a job", 60)
    await pulse.failed("another", 60, ValueError())
    await measures.look(relay_engine)
    job = "stratum_job_failing"
    assert REGISTRY.get_sample_value(job, {"step": "a job"}) == 0
    assert REGISTRY.get_sample_value(job, {"step": "another"}) == 1
    assert (REGISTRY.get_sample_value("stratum_oldest_event_seconds") or 0) >= 0


async def test_a_full_core_asks_to_come_again_and_still_says_it_lives() -> None:
    go, full, inside = asyncio.Event(), asyncio.Event(), 0

    async def slow(scope: Any, receive: Any, send: Any) -> None:
        nonlocal inside
        inside += 1
        if inside == guard.MOST_AT_ONCE:
            full.set()
        if not scope["path"].startswith("/health"):
            await go.wait()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    app = guard.Guard(slow, frozenset())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://core.test"
    ) as http:
        waiting = [asyncio.create_task(http.get("/v1/me")) for _ in range(guard.MOST_AT_ONCE)]
        await full.wait()
        refused = await http.get("/v1/me")
        assert (refused.status_code, refused.json()["code"]) == (503, "busy")
        assert refused.headers["retry-after"] == "2"
        assert (await http.get("/health")).status_code == 200
        go.set()
        assert {r.status_code for r in await asyncio.gather(*waiting)} == {200}
        # Every place is free again
        assert (await http.get("/v1/me")).status_code == 200
