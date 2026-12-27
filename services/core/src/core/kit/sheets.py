"""Reading and writing CSV, the way spreadsheets make and open it."""

import csv
import io
import re
from collections.abc import Iterable, Sequence
from decimal import Decimal

from core.kit.errors import Problem

# Blanks after a separator. A line break is one itself, so a run of them is not read again and again
_AFTER = r"([;,|\t\r\n][^\S\t\r\n]*)"


def safe(value: object) -> str:
    """A spreadsheet runs a cell that starts like a formula, so it is made plain text. Some split
    cells at other signs than a comma, so what follows those is made plain too. Numbers stay
    numbers: as text, one below zero would be left out of a sum."""
    if isinstance(value, int | float | Decimal):
        return str(value)
    cell = "" if value is None else str(value)
    cell = re.sub(_AFTER + r"(?=[=+@-])", r"\1'", cell)
    return f"'{cell}" if cell[:1] in ("=", "+", "-", "@", "\t", "\r") else cell


def unsafe(cell: str) -> str:
    """What `safe` was given, so a file that came from here reads as it was."""
    cell = cell[1:] if re.match(r"'[=+@\t\r-]", cell) else cell
    return re.sub(_AFTER + r"'(?=[=+@-])", r"\1", cell)


def rows(cells: Iterable[Sequence[object]]) -> str:
    out = io.StringIO()
    csv.writer(out, quoting=csv.QUOTE_ALL).writerows([safe(c) for c in row] for row in cells)
    return out.getvalue()


def write(head: Sequence[str], cells: Iterable[Sequence[object]]) -> str:
    return rows([head]) + rows(cells)


def read(raw: str, *, separator: str = ",") -> list[tuple[int, list[str]]]:
    """Rows that hold something, each with its number in the file."""
    try:
        lines = csv.reader(io.StringIO(raw.lstrip("\ufeff")), delimiter=separator)
        return [
            (n, [c.strip() for c in row])
            for n, row in enumerate(lines, 1)
            if any(c.strip() for c in row)
        ]
    except csv.Error as e:
        raise Problem(422, "csv_broken", "This file cannot be read as CSV") from e
