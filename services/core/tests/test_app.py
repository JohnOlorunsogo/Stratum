"""What the API as a whole promises, whichever endpoint is called."""

import pytest
from opentelemetry.sdk.trace import TracerProvider

from core.app import _without_codes, create_app
from core.kit.config import settings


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
