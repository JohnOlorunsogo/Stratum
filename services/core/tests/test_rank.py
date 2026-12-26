import pytest
from hypothesis import given
from hypothesis import strategies as st

from core.kit.rank import after_last, between


@given(st.lists(st.integers(0, 10_000) | st.none(), min_size=1, max_size=80))
def test_cards_can_be_added_and_dropped_anywhere(drops: list[int | None]) -> None:
    ranks: list[str] = []
    for d in drops:
        if d is None:
            ranks.append(after_last(ranks[-1] if ranks else None))
            continue
        i = d % (len(ranks) + 1)
        new = between(ranks[i - 1] if i else None, ranks[i] if i < len(ranks) else None)
        ranks.insert(i, new)
    assert ranks == sorted(set(ranks))
    assert not any(r.endswith("0") for r in ranks)


def test_adding_to_the_end_keeps_order_and_stays_short() -> None:
    ranks = [after_last(None)]
    for _ in range(5000):
        ranks.append(after_last(ranks[-1]))
    assert ranks == sorted(set(ranks))
    assert max(map(len, ranks)) == 8


def test_the_end_of_the_space_still_works() -> None:
    assert after_last("zzzzzzzz") > "zzzzzzzz"


def test_wrong_order_is_refused() -> None:
    with pytest.raises(ValueError, match="out of order"):
        between("b", "a")
