"""What people write in the cells of a spreadsheet, read as values. None when it makes no sense."""

import re
from datetime import date
from decimal import Decimal
from typing import Literal

from core.kit import money
from core.work.fields import LARGEST
from core.work.rich_text import clean

type Order = Literal["day_first", "month_first"]

_MONTHS = {
    m: n
    for n, m in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
    )
}
# A time may follow, and nothing else: "2026-05-01 or later" is not that day
_TIME = r"(?:[T ]+\d{1,2}:\d{2}[\d:.,+ -]*(?:[ap]\.?m\.?|Z|UTC|GMT)?)?"
_ISO = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})" + _TIME, re.IGNORECASE)
_NUMBERS = re.compile(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})" + _TIME, re.IGNORECASE)
_DAY_MONTH = re.compile(r"(\d{1,2})[-. ]+([a-z]{3,9})[-,. ]+(\d{4})", re.IGNORECASE)
_MONTH_DAY = re.compile(r"([a-z]{3,9})[-. ]+(\d{1,2})[-,. ]+(\d{4})", re.IGNORECASE)


def day(cell: str, order: Order) -> date | None:
    if m := _ISO.fullmatch(cell):
        year, month, on = (int(g) for g in m.groups())
    elif m := _NUMBERS.fullmatch(cell):
        a, b, year = (int(g) for g in m.groups())
        on, month = (a, b) if order == "day_first" else (b, a)
    elif m := _DAY_MONTH.fullmatch(cell):
        on, month, year = int(m[1]), _MONTHS.get(m[2][:3].lower(), 0), int(m[3])
    elif m := _MONTH_DAY.fullmatch(cell):
        on, month, year = int(m[2]), _MONTHS.get(m[1][:3].lower(), 0), int(m[3])
    else:
        return None
    try:
        return date(year, month, on) if year >= 1900 else None
    except ValueError:
        return None


def day_order(cells: list[str]) -> Order | None:
    """Which way round the dates are, when one of them can only be read in one way."""
    for cell in cells:
        if m := _NUMBERS.fullmatch(cell):
            if int(m[1]) > 12:
                return "day_first"
            if int(m[2]) > 12:
                return "month_first"
    return None


def number(cell: str, *, comma: bool = False) -> Decimal | None:
    """Reads "1,234.5", "1.234,5" and "1 234.5" alike. One lone sign before three digits, as in
    "1,234", is a decimal sign only when it is the one this file uses: a comma if `comma`."""
    # \u2019 is a curly apostrophe and \u2212 a real minus sign
    text = re.sub(r"[\s'\u2019]", "", cell).replace("\u2212", "-")
    signs = re.findall(r"[.,]", text)
    whole, rest = text, ""
    if signs:
        last = signs[-1]
        lone = len(signs) == 1 and re.fullmatch(r"-?[1-9]\d{0,2}[.,]\d{3}", text)
        if (last == "," if comma else last == ".") if lone else signs.index(last) == len(signs) - 1:
            whole, rest = text.rsplit(last, 1)
            if not re.fullmatch(r"[0-9]+", rest):
                return None
        if "." in whole and "," in whole:
            return None
        groups = re.split(r"[.,]", whole)
        if len(groups) > 1:
            if not re.fullmatch(r"-?[0-9]{1,3}", groups[0]):
                return None
            if not all(re.fullmatch(r"[0-9]{3}", g) for g in groups[1:]):
                return None
            whole = "".join(groups)
    if not re.fullmatch(r"-?[0-9]{1,16}", whole) or len(rest) > 10:
        return None
    value = Decimal(f"{whole}.{rest}" if rest else whole)
    return value if abs(value) <= LARGEST else None


_SIGNS = {"€": "EUR", "$": "USD", "£": "GBP", "₦": "NGN", "¥": "JPY"}


def minor(cell: str, currency: str, *, comma: bool = False) -> int | None:
    """An amount in minor units. One that names another currency makes no sense here."""
    text = cell
    for sign, code in _SIGNS.items():
        text = text.replace(sign, f" {code} ")
    named = re.findall(r"[A-Za-z]+", text)
    if any(n.upper() != currency for n in named):
        return None
    value = number(re.sub(r"[A-Za-z]+", "", text), comma=comma)
    if value is None:
        return None
    exact = value.scaleb(money.digits(currency))
    return int(exact) if exact == int(exact) and abs(exact) <= LARGEST else None


_PART = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(h(?:(?:ou)?rs?)?|m(?:in(?:ute)?s?)?)(?![a-z])\s*", re.IGNORECASE
)


def seconds(cell: str) -> int | None:
    """ "2h 30m", "1.5h", "90m" or "1:30". A bare number is hours."""
    if len(cell) > 40:
        return None
    if m := re.fullmatch(r"(\d{1,6}):([0-5]\d)(?::[0-5]\d)?", cell):
        total = Decimal(int(m[1]) * 3600 + int(m[2]) * 60)
    elif re.fullmatch(r"\d{1,9}([.,]\d+)?", cell):
        total = Decimal(cell.replace(",", ".")) * 3600
    elif cell and not _PART.sub("", cell):
        total = sum(
            (
                Decimal(n.replace(",", ".")) * (3600 if unit[0] in "hH" else 60)
                for n, unit in _PART.findall(cell)
            ),
            Decimal(0),
        )
    else:
        return None
    return round(total) if total <= 2**31 - 1 else None


_PRIORITIES = {
    0: "critical urgent highest blocker p0",
    1: "high important major p1",
    2: "normal medium moderate default none p2",
    3: "low lowest minor trivial p3",
}
_PRIORITY = {word: n for n, words in _PRIORITIES.items() for word in words.split()}


def priority(cell: str) -> int | None:
    return _PRIORITY.get(cell.casefold())


def emails(cell: str) -> list[str]:
    """From "ben@example.com, Cleo <cleo@example.com>". Anything else stays as it is written."""
    out = []
    for part in re.split(r"[,;|\n]", cell):
        inside = re.search(r"<([^<>@]+@[^<>@]+)>", part)
        if word := (inside[1] if inside else part).strip().lower():
            out.append(word)
    return list(dict.fromkeys(out))


def fold(text: str) -> str:
    """The same for words that only capitals tell apart, both to a person and to the database: that
    lowers letter by letter, so to it "İ" is "i"."""
    return "".join(c.lower()[:1] for c in text).casefold()


def words(cell: str) -> list[str]:
    """Names in one cell, each once whatever its capitals."""
    found: dict[str, str] = {}
    for part in re.split(r"[,;|\n]", cell):
        if word := part.strip():
            found.setdefault(fold(word), word)
    return list(found.values())


def document(cell: str) -> dict[str, object] | None:
    """A description, one paragraph for each line. Raises ValueError when it is too long."""
    lines = [line.rstrip() for line in cell.splitlines()]
    return clean(
        {
            "type": "doc",
            "content": [
                {"type": "paragraph", "content": [{"type": "text", "text": line}]}
                if line
                else {"type": "paragraph"}
                for line in lines or [""]
            ],
        }
    )
