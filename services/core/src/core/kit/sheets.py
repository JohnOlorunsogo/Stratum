"""Reading and writing CSV, the way spreadsheets make and open it."""

import csv
import io
import re
from collections.abc import Iterable, Sequence

from core.kit.errors import Problem


def safe(value: object) -> str:
    """A spreadsheet runs a cell that starts like a formula, so it is made plain text. Some split
    cells at other signs than a comma, so what follows those is made plain too."""
    cell = "" if value is None else str(value)
    cell = re.sub(r"([;,|\t\r\n]\s*)(?=[=+@-])", r"\1'", cell)
    return f"'{cell}" if cell[:1] in ("=", "+", "-", "@", "\t", "\r") else cell


def write(head: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    out = io.StringIO()
    w = csv.writer(out, quoting=csv.QUOTE_ALL)
    w.writerow(head)
    w.writerows([safe(c) for c in row] for row in rows)
    return out.getvalue()


def read(raw: str, *, separator: str = ",") -> list[tuple[int, list[str]]]:
    """Rows that hold something, each with its number in the file."""
    try:
        rows = csv.reader(io.StringIO(raw.lstrip("\ufeff")), delimiter=separator)
        return [
            (n, [c.strip() for c in row])
            for n, row in enumerate(rows, 1)
            if any(c.strip() for c in row)
        ]
    except csv.Error as e:
        raise Problem(422, "csv_broken", "This file cannot be read as CSV") from e
