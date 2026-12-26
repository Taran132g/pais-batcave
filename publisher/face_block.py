"""The "face" block of the skin tracker's page: dated numbers per face region, for the site's 3D model.

Everything is numbers, dates and short text. No photos or file names get through, and the only part that describes
Taran's own face is "likeness" (publisher.likeness): shape, tones and coarse grids, for the private page.
A series lines up with "photos" by position, so one bad photo date drops the block rather than shifting the rest.
"""
from publisher.clean import dicts, is_date, num, obj, pair, text
from publisher.likeness import clean_likeness

REGIONS = ("forehead", "nose", "cheek_right", "cheek_left", "beardline_right", "beardline_left")
MEASURES = ("spots", "red", "shine", "texture")
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _series(value, count: int) -> list | None:
    """One number or null per photo, or None when the length is off or nothing was measured."""
    if not isinstance(value, list) or len(value) != count:
        return None
    cleaned = [num(v) for v in value]
    return cleaned if any(v is not None for v in cleaned) else None


def _photos(raw) -> list[dict] | None:
    photos = dicts(raw)
    dates = [p.get("date") for p in photos]
    if not photos or not all(map(is_date, dates)) or dates != sorted(dates):
        return None
    return [{"date": p["date"], **({"approx": True} if p.get("approx") is True else {})} for p in photos]


def _measure(raw: dict, count: int) -> dict | None:
    whole = _series(raw.get("whole"), count)
    if whole is None:
        return None
    by_region = obj(raw.get("regions"))
    regions = {r: s for r in REGIONS if (s := _series(by_region.get(r), count))}
    return {"unit": text(raw.get("unit")), "whole": whole, "regions": regions,
            "swing": pair(raw.get("swing")), "verdict": text(raw.get("verdict"))}


def _spots(raw, count: int) -> list[list]:
    """[photo index, x, y, size in mm], with x and y on the flat generic face (0 to 1)."""
    rows = [s for s in raw if isinstance(s, list) and len(s) == 4 and all(num(v) is not None for v in s)] if isinstance(raw, list) else []
    return [s for s in rows if isinstance(s[0], int) and 0 <= s[0] < count and 0 <= s[1] <= 1 and 0 <= s[2] <= 1 and s[3] > 0]


def _shape(raw, count: int) -> dict | None:
    raw = obj(raw)
    index = _series(raw.get("index"), count)
    if index is None:
        return None
    return {"index": index, "cheek": _series(raw.get("cheek"), count), "jaw": _series(raw.get("jaw"), count),
            "swing": pair(raw.get("swing")), "verdict": text(raw.get("verdict"))}


def _body_fat(raw) -> dict | None:
    ranges = [{"label": text(r.get("label")), "lo": r["lo"], "hi": r["hi"]} for r in dicts(obj(raw).get("ranges"))
              if text(r.get("label")) and pair([r.get("lo"), r.get("hi")])]
    return {"ranges": ranges, "verdict": text(obj(raw).get("verdict"))} if ranges else None


def _known(value, allowed: tuple) -> list[str]:
    return [a for a in allowed if a in value] if isinstance(value, list) else []


def _products(raw) -> list[dict]:
    return [{"name": text(p.get("name")), "when": text(p.get("when")), "note": text(p.get("note")),
             "starts": p["starts"] if is_date(p.get("starts")) else "",
             "days": _known(p.get("days"), DAYS), "regions": _known(p.get("regions"), REGIONS),
             "measures": _known(p.get("measures"), MEASURES)}
            for p in dicts(raw) if text(p.get("name"))]


def clean_face(raw) -> dict | None:
    """Keep only what the model draws, or None when there is nothing to draw."""
    raw = obj(raw)
    photos = _photos(raw.get("photos"))
    if photos is None:
        return None
    count, given = len(photos), obj(raw.get("measures"))
    measures = {m: v for m in MEASURES if (v := _measure(obj(given.get(m)), count))}
    if not measures:
        return None
    notes = obj(raw.get("region_notes"))
    return {
        "photos": photos, "measures": measures, "spot_map": _spots(raw.get("spot_map"), count),
        "shape": _shape(raw.get("shape"), count), "body_fat": _body_fat(raw.get("body_fat")),
        "weights": [{"date": w["date"], "lb": w["lb"]} for w in dicts(raw.get("weights"))
                    if is_date(w.get("date")) and num(w.get("lb")) is not None],
        "routine": [{"date": r["date"], "label": text(r.get("label")), **({"until": r["until"]} if is_date(r.get("until")) else {})}
                    for r in dicts(raw.get("routine"))
                    if is_date(r.get("date")) and text(r.get("label"))],
        "products": _products(raw.get("products")),
        "region_notes": {r: text(notes[r]) for r in REGIONS if text(notes.get(r))},
        "weekly_from": raw["weekly_from"] if is_date(raw.get("weekly_from")) else "",
        "likeness": clean_likeness(raw.get("likeness"), count),
    }
