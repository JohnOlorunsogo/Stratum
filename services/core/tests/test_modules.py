"""Modules meet only through public.py, so each can become a service later."""

import ast
from pathlib import Path

from core.kit.db import Module

SRC = Path(__file__).parent.parent / "src/core"
MODULES = {m.value for m in Module}


def imports(file: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(file.read_text())):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found |= {f"{node.module}.{a.name}" for a in node.names}
    return found


def test_modules_meet_only_through_public() -> None:
    wrong = []
    for file in SRC.rglob("*.py"):
        home = file.relative_to(SRC).parts[0]
        for name in imports(file):
            parts = name.split(".")
            if parts[0] != "core" or len(parts) < 2 or parts[1] not in MODULES | {"kit"}:
                continue
            target = parts[1]
            if home == "kit" and target != "kit":
                wrong.append(f"{file.name} in kit imports {name}")
            if home in MODULES and target in MODULES - {home} and parts[2:3] != ["public"]:
                wrong.append(f"{file.relative_to(SRC)} imports {name}")
    assert wrong == []


def test_sql_names_only_its_own_schema() -> None:
    """The database refuses this too. Here it fails before it reaches one."""
    wrong = []
    for module in MODULES:
        for file in (SRC / module).rglob("*.py"):
            for node in ast.walk(ast.parse(file.read_text())):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    wrong += [
                        f"{file.relative_to(SRC)} names {other}."
                        for other in MODULES - {module}
                        if f"FROM {other}." in node.value or f"JOIN {other}." in node.value
                    ]
    assert wrong == []
