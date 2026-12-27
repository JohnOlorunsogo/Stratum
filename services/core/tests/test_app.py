"""What the API as a whole promises, whichever endpoint is called."""

from collections import Counter

import pytest
from opentelemetry.sdk.trace import TracerProvider

import core.app as app_module
from core.app import _without_codes, create_app
from core.kit.config import settings
from core.kit.logs import log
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
    monkeypatch.setattr(app_module, "SLOW", 0)
    monkeypatch.setattr(log, "propagate", True)
    r = await world.a.owner.http.get(f"{world.a.path}/search/tasks?q=secret")
    assert r.status_code == 200
    [line] = [x for x in caplog.records if x.message == "slow request"]
    assert vars(line)["route"] == "/search/tasks"
