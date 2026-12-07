"""Original product prices are independent of a calculated sales average."""
import re
from decimal import Decimal

_NUMBER = r"\d+(?:\.\d{1,2})?"
_RANGE = re.compile(rf"^({_NUMBER})\s*[-~～—–至]\s*({_NUMBER})$")
_LIMIT = Decimal("9999999999.99")


def price_range(value):
    match = _RANGE.fullmatch(str(value or "").strip())
    if not match:
        return None
    low, high = map(Decimal, match.groups())
    return (low, high) if low <= high <= _LIMIT else None


def display_price(record):
    return getattr(record, "price_raw", None) or getattr(record, "price", None)
