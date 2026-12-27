"""Write the published contracts: the API description and one schema for each event.

    python -m core.contracts

The pipeline runs this and fails when the committed files differ, so a contract never changes
without showing up in review.
"""

import json
from pathlib import Path

from core.app import create_app
from core.console.app import create_app as create_console
from core.kit.events import REGISTRY, Envelope
from core.kit.money import DIGITS

PACKAGES = Path(__file__).parents[4] / "packages"


def _write(path: Path, content: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, indent=2, sort_keys=True) + "\n")


def main() -> None:
    _write(PACKAGES / "api-client/openapi.json", create_app().openapi())
    _write(PACKAGES / "api-client/console.json", create_console().openapi())
    _write(PACKAGES / "api-client/src/currency-digits.json", DIGITS)
    folder = PACKAGES / "event-schemas"
    for old in folder.glob("*.json"):
        old.unlink()
    for kind in REGISTRY.values():
        schema = Envelope.model_json_schema(mode="serialization")
        data = kind.data.model_json_schema(mode="serialization")
        schema["title"] = kind.name
        schema["description"] = f"Published on {kind.topic}"
        schema["properties"]["type"] = {"const": kind.name}
        schema["properties"]["data"] = {k: v for k, v in data.items() if k != "title"}
        _write(folder / f"{kind.name}.json", schema)


if __name__ == "__main__":
    main()
