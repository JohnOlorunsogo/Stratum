"""Short word lists, one entry on each line."""

from importlib.resources import files


def words(name: str) -> frozenset[str]:
    return frozenset(files(__name__).joinpath(name).read_text().split())
