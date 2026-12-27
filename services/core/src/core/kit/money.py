"""Money is a whole number of minor units plus a currency. This is for showing it to people."""

from decimal import Decimal

# ISO 4217: most currencies have two digits after the point
_NONE = "BIF CLP DJF GNF ISK JPY KMF KRW PYG RWF UGX UYI VND VUV XAF XOF XPF"
_THREE = "BHD IQD JOD KWD LYD OMR TND"
_FOUR = "CLF UYW"
# Published for the web app: browsers count some currencies the way shops do, not the way banks do
DIGITS = {c: n for n, all_ in ((0, _NONE), (3, _THREE), (4, _FOUR)) for c in all_.split()}


def digits(currency: str) -> int:
    return DIGITS.get(currency, 2)


def major(minor: int, currency: str) -> Decimal:
    """1050 EUR cents is 10.50."""
    return Decimal(minor).scaleb(-digits(currency))
