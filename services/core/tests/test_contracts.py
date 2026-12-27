"""Published contracts match the code, and events match their contracts."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core import contracts
from core.kit.events import Relay
from tests.world import World


def test_committed_contracts_are_up_to_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    committed = contracts.PACKAGES
    # Only the application's own events, not the ones other tests define
    real = {k: v for k, v in contracts.REGISTRY.items() if "test_" not in k}
    monkeypatch.setattr(contracts, "REGISTRY", real)
    monkeypatch.setattr(contracts, "PACKAGES", tmp_path)
    contracts.main()
    new = {p.relative_to(tmp_path): p.read_text() for p in tmp_path.rglob("*.json")}
    old = {
        p.relative_to(committed): p.read_text()
        for p in [
            committed / "api-client/openapi.json",
            committed / "api-client/console.json",
            committed / "api-client/src/currency-digits.json",
            *(committed / "event-schemas").glob("*.json"),
        ]
    }
    assert new == old, "run `make generate` and commit the result"


async def test_published_events_match_their_schemas(
    world: World, relay_engine: AsyncEngine
) -> None:
    while await Relay(relay_engine).run_once():
        pass
    async with relay_engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT envelope FROM events.event_log WHERE org_id = :o"), {"o": world.a.id}
        )
        envelopes = [r.envelope for r in rows]
    assert {e["type"] for e in envelopes} >= {"work.task.created", "work.project.created"}
    for e in envelopes:
        schema = json.loads((contracts.PACKAGES / f"event-schemas/{e['type']}.json").read_text())
        Draft202012Validator(schema).validate(e)
