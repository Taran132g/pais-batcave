"""The skin tracker's drawn likeness: face shape, a few tones and coarse grids, for the private page only.

A finer grid would start to look like a photo, so grids over MAX_GRID cells a side are refused. The parts only make
sense together, so one bad part drops the whole block and the site goes without that view.
"""
import re

from publisher.clean import num, obj

POINTS = 468
MAX_REACH = 20_000  # 20 cm from the middle of the face, in thousandths
MAX_GRID = 48
TONES = ("skin", "hair", "lips", "iris")
HEX = re.compile(r"#[0-9a-f]{6}")


def _shape(value) -> list[int] | None:
    ok = isinstance(value, list) and len(value) == POINTS * 3 and all(type(v) is int and abs(v) <= MAX_REACH for v in value)
    return value if ok else None


def _irises(value) -> list[list] | None:
    """Right then left: [x, y, half width, half height] on the flat face."""
    ok = isinstance(value, list) and len(value) == 2 and all(
        isinstance(oval, list) and len(oval) == 4 and all(num(v) is not None and 0 < v < 1 for v in oval) for oval in value)
    return value if ok else None


def _tones(value) -> dict | None:
    given = obj(value)
    ok = all(isinstance(given.get(t), str) and HEX.fullmatch(given[t]) for t in TONES)
    return {t: given[t] for t in TONES} if ok else None


def _is_grid(value, size: int, letters: str) -> bool:
    return isinstance(value, str) and re.fullmatch(f"[{letters}]{{{size * size}}}", value) is not None


def _grids(value, size: int, count: int) -> list | None:
    """One grid or null per photo; a dash is a cell that wasn't seen."""
    ok = isinstance(value, list) and len(value) == count and any(v is not None for v in value) and all(
        v is None or _is_grid(v, size, "0-9a-z-") for v in value)
    return value if ok else None


def _shares(value, count: int) -> list | None:
    ok = isinstance(value, list) and len(value) == count and all(v is None or (num(v) is not None and 0 <= v <= 1) for v in value)
    return value if ok else None


def clean_likeness(raw, count: int) -> dict | None:
    raw, size = obj(raw), obj(raw).get("grid")
    if type(size) is not int or not 0 < size <= MAX_GRID or not _is_grid(raw.get("hair"), size, "0-9a-z"):
        return None
    kept = {"shape": _shape(raw.get("shape")), "irises": _irises(raw.get("irises")), "tones": _tones(raw.get("tones")),
            "grid": size, "hair": raw["hair"], "red": _grids(raw.get("red"), size, count),
            "shine": _grids(raw.get("shine"), size, count), "beard": _shares(raw.get("beard"), count)}
    return None if any(v is None for v in kept.values()) else kept
