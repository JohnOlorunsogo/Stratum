"""What the import makes of the cells of a spreadsheet."""

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from core.kit import sheets
from core.work import cells
from core.work.imports import code_for


@pytest.mark.parametrize(
    ("cell", "day_first", "month_first"),
    [
        ("2026-05-04", date(2026, 5, 4), date(2026, 5, 4)),
        ("2026/5/4", date(2026, 5, 4), date(2026, 5, 4)),
        ("2026-05-04T10:00:00Z", date(2026, 5, 4), date(2026, 5, 4)),
        ("04/05/2026", date(2026, 5, 4), date(2026, 4, 5)),
        ("4.5.2026 09:30", date(2026, 5, 4), date(2026, 4, 5)),
        ("31/12/2026", date(2026, 12, 31), None),
        ("4 May 2026", date(2026, 5, 4), date(2026, 5, 4)),
        ("04-May-2026", date(2026, 5, 4), date(2026, 5, 4)),
        ("May 4, 2026", date(2026, 5, 4), date(2026, 5, 4)),
        ("30/02/2026", None, None),
        ("04/05/26", None, None),
        ("0026-05-04", None, None),
        ("4 Foo 2026", None, None),
        ("soon", None, None),
    ],
)
def test_dates(cell: str, day_first: date | None, month_first: date | None) -> None:
    assert cells.day(cell, "day_first") == day_first
    assert cells.day(cell, "month_first") == month_first


def test_which_way_round_dates_are() -> None:
    assert cells.day_order(["", "04/05/2026", "31/05/2026"]) == "day_first"
    assert cells.day_order(["04/05/2026", "05/31/2026"]) == "month_first"
    assert cells.day_order(["04/05/2026", "2026-05-31", "13"]) is None


@pytest.mark.parametrize(
    ("cell", "point", "comma"),
    [
        ("1234", "1234", "1234"), ("-5", "-5", "-5"), ("1.5", "1.5", "1.5"), ("1,5", "1.5", "1.5"),
        ("1,234.5", "1234.5", "1234.5"), ("1.234,5", "1234.5", "1234.5"),
        ("1 234,5", "1234.5", "1234.5"), ("1'234'567", "1234567", "1234567"),
        ("1,234", "1234", "1.234"), ("1.234", "1.234", "1234"),
        ("1,234,567", "1234567", "1234567"), ("0,125", "0.125", "0.125"),
        ("1,23,4", None, None), ("1.2.3", None, None), ("12a", None, None), ("", None, None),
        ("1e5", None, None), ("NaN", None, None), ("9" * 17, None, None), (".", None, None),
    ],
)  # fmt: skip
def test_numbers(cell: str, point: str | None, comma: str | None) -> None:
    assert cells.number(cell) == (None if point is None else Decimal(point))
    assert cells.number(cell, comma=True) == (None if comma is None else Decimal(comma))


@given(st.decimals(-(10**12), 10**12, places=2))
def test_every_amount_reads_as_it_is_written(amount: Decimal) -> None:
    text = f"{amount:,.2f}"
    assert cells.number(text) == amount
    other = text.replace(",", " ").replace(".", ",")
    assert cells.number(other, comma=True) == amount
    assert cells.minor(f"€{text}", "EUR") == int(amount * 100)


def test_money() -> None:
    assert cells.minor("1,234.50 EUR", "EUR") == 123450
    assert cells.minor("¥ 1,234", "JPY") == 1234
    assert cells.minor("$5", "EUR") is None
    assert cells.minor("5.123", "EUR") is None
    assert cells.minor("1.5", "JPY") is None


@pytest.mark.parametrize(
    ("cell", "secs"),
    [
        ("2h 30m", 9000), ("1.5h", 5400), ("1,5", 5400), ("90m", 5400), ("1:30", 5400), ("2", 7200),
        ("3 hours", 10800), ("0", 0), ("2d", None), ("h", None), ("-1", None), ("", None),
        ("99999999999", None), ("1:75", None),
    ],
)  # fmt: skip
def test_durations(cell: str, secs: int | None) -> None:
    assert cells.seconds(cell) == secs


def test_lists() -> None:
    assert cells.emails("Ben@x.test, Cleo Marsh <cleo@x.test>; ben@x.test") == [
        "ben@x.test", "cleo@x.test",
    ]  # fmt: skip
    assert cells.words("Web, copy; web | WEB,,") == ["Web", "copy"]
    assert [cells.priority(w) for w in ("Critical", "HIGH", "medium", "p3", "so-so")] == [
        0, 1, 2, 3, None,
    ]  # fmt: skip


def test_descriptions() -> None:
    doc = cells.document("One\n\nTwo <script>")
    assert doc is not None
    assert [p.get("content") for p in doc["content"]] == [  # type: ignore[attr-defined]
        [{"type": "text", "text": "One"}], None, [{"type": "text", "text": "Two <script>"}],
    ]  # fmt: skip
    with pytest.raises(ValueError, match="at most"):
        cells.document("x" * 50_001)


@given(st.text(max_size=40))
def test_an_export_reads_as_it_was(cell: str) -> None:
    # One that was written with a quote before a sign cannot be told from one made safe
    if "'" not in cell:
        assert sheets.unsafe(sheets.safe(cell)) == cell


def test_codes_for_new_projects() -> None:
    assert code_for("Harbor website", ()) == "HARB"
    assert code_for("Harbor website", ("HARB", "HARB2")) == "HARB3"
    assert code_for("Annual report for 2026", ()) == "ARF2"
    assert code_for("Été à la mer", ()) == "EALM"
    assert code_for("東京", ()) == "PR"
    assert code_for("2026", ()) == "PR"
