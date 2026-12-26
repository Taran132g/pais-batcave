"""Small checks for hand-written or generated JSON before any of it is published."""
import math
from datetime import date


def text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def dicts(value) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def obj(value) -> dict:
    return value if isinstance(value, dict) else {}


def num(value) -> float | int | None:
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return value if ok else None


def is_date(value) -> bool:
    try:
        return isinstance(value, str) and bool(date.fromisoformat(value))
    except ValueError:
        return False


def pair(value) -> list | None:
    """[lo, hi] when both are numbers in order."""
    if not isinstance(value, list) or len(value) != 2 or any(num(v) is None for v in value):
        return None
    return value if value[0] <= value[1] else None
