"""Order keys that let a card move without renumbering its neighbours.

A rank is a base-36 fraction written without its leading "0.". There is always room between two
different ranks, and plain byte order is the display order.
"""

DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


def between(before: str | None, after: str | None) -> str:
    """A rank strictly between two others. None means the start or the end of the list."""
    low, high = before or "", after
    if high is not None and low >= high:
        raise ValueError("ranks are out of order")
    out = ""
    i = 0
    while True:
        lo = DIGITS.index(low[i]) if i < len(low) else 0
        hi = DIGITS.index(high[i]) if high is not None and i < len(high) else len(DIGITS)
        if hi - lo > 1:
            return out + DIGITS[(lo + hi) // 2]
        out += DIGITS[lo]
        if hi > lo:
            # Already below `after`, so only `before` still limits the rest
            high = None
        i += 1


_WIDTH = 8
_STEP = 36**3


def after_last(last: str | None) -> str:
    """A rank for adding to the end. Counts up at a fixed width, so long lists keep short ranks:
    there is room for 30 million additions. Never ends in 0, because nothing fits between "a"
    and "a0"."""
    if last is None:
        return "h" + "0" * (_WIDTH - 2) + "1"
    value = int(last[:_WIDTH].ljust(_WIDTH, "0"), 36) // 36 * 36 + _STEP + 1
    if value >= 36**_WIDTH:
        return last + "h"
    out = ""
    for _ in range(_WIDTH):
        value, digit = divmod(value, 36)
        out = DIGITS[digit] + out
    return out
