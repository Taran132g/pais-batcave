"""Strength log for the Gym tab: sets Taran logs from his phone, PRs, and how they compare to other people.

Comparisons, each labeled with where it comes from:
  * Percentile among raw powerlifting competitors (squat/bench/deadlift only), matched on bodyweight AND age
    class — real data from OpenPowerlifting, built by tools/build_strength_standards.py. Competitors are the
    strongest sliver of lifters, so this is a tough yardstick.
  * A gym tier (beginner -> elite) and an estimated percentile among people who train, from bodyweight
    multiples. These are Claude's estimates from common strength-standard tables, NOT a dataset.

Lift kinds: "max" = estimated one-rep max; "event" = heaviest weight moved (carries, yoke, stones);
"reps" = bodyweight reps (pull-ups); "weighted_bw" = added weight on a bodyweight lift (dips), rated by the
estimated one-rep max of bodyweight + added weight.

Stored in data/lifts.json: {"profile": {...}, "sets": [...]}. Pure functions are unit-tested; the API lives in app.py.
"""
import json
import os
import secrets
from bisect import bisect_right
from datetime import date

from . import config

LIFTS_FILE = config.ROOT / "data/lifts.json"
STANDARDS_FILE = config.ROOT / "cave/strength_standards.json"
LB_PER_KG = 2.20462
CM_PER_IN = 2.54
MAX_REPS_FOR_E1RM = 12       # Epley gets unreliable past ~12 reps; such sets still count, just not toward e1RM PRs
MAX_SETS = 20_000
TIERS = ["Beginner", "Novice", "Intermediate", "Advanced", "Elite"]
# Estimated share of people who train that each tier's cut point beats (Claude's estimate, not a dataset)
TIER_PERCENTILES = [10, 30, 55, 80, 95]
FEMALE_FACTOR = 0.65         # rough: women's standards as a share of men's at the same bodyweight multiple
# OpenPowerlifting age classes (lower bound, label)
AGE_CLASSES = [(13, "13-15"), (16, "16-17"), (18, "18-19"), (20, "20-23"), (24, "24-34"), (35, "35-39"),
               (40, "40-44"), (45, "45-49"), (50, "50-54"), (55, "55-59"), (60, "60-64"), (65, "65-69"), (70, "70-74")]

# id: (label, kind, competition-data key or None, male tier cut points)
# cut points are bodyweight multiples, except "reps" (rep counts)
LIFTS = {
    "squat": ("Back squat", "max", "squat", [0.75, 1.25, 1.5, 2.25, 2.75]),
    "bench": ("Bench press", "max", "bench", [0.5, 1.0, 1.25, 1.75, 2.0]),
    "incline_smith": ("Incline bench (Smith machine)", "max", None, [0.45, 0.8, 1.05, 1.4, 1.7]),
    "deadlift": ("Deadlift", "max", "deadlift", [1.0, 1.5, 2.0, 2.5, 3.0]),
    "ohp": ("Overhead press", "max", None, [0.4, 0.55, 0.75, 1.0, 1.25]),
    "pullup": ("Pull-ups", "reps", None, [1, 5, 12, 20, 30]),
    "dip": ("Weighted dip", "weighted_bw", None, [1.0, 1.15, 1.35, 1.6, 1.85]),
    "pulldown": ("Lat pulldown", "max", None, [0.5, 0.8, 1.1, 1.4, 1.7]),
    "row": ("Seated cable row", "max", None, [0.5, 0.8, 1.1, 1.4, 1.75]),
    "pushdown": ("Triceps pushdown", "max", None, [0.25, 0.45, 0.65, 0.9, 1.15]),
    "log": ("Log press", "max", None, [0.5, 0.7, 0.95, 1.25, 1.55]),
    "axle_dl": ("Axle deadlift", "max", None, [0.9, 1.3, 1.75, 2.2, 2.6]),
    "farmers": ("Farmer's carry (per hand)", "event", None, [0.5, 0.75, 1.0, 1.4, 1.8]),
    "yoke": ("Yoke carry", "event", None, [1.5, 2.25, 3.0, 4.0, 5.0]),
    "stone": ("Atlas stone", "event", None, [0.6, 0.9, 1.2, 1.6, 2.0]),
    "sandbag": ("Sandbag carry", "event", None, [0.5, 0.8, 1.1, 1.5, 2.0]),
}
BODYWEIGHT_KINDS = ("reps", "weighted_bw")   # weight field = added weight, may be 0
DEFAULT_PROFILE = {"bodyweight_kg": 70.3, "sex": "M", "unit": "lb", "age": None, "height_cm": None}


class LiftError(ValueError):
    pass


def to_kg(weight: float, unit: str) -> float:
    return weight / LB_PER_KG if unit == "lb" else weight


def e1rm(weight: float, reps: int) -> float | None:
    """Epley estimate; a single is the weight itself."""
    if reps < 1 or reps > MAX_REPS_FOR_E1RM:
        return None
    return weight if reps == 1 else weight * (1 + reps / 30)


def validate_set(body: dict) -> dict:
    lift = body.get("lift")
    if lift not in LIFTS:
        raise LiftError("Unknown lift.")
    bodyweight_lift = LIFTS[lift][1] in BODYWEIGHT_KINDS
    try:
        weight = float(body.get("weight") or 0) if bodyweight_lift else float(body.get("weight"))
        reps = int(body["reps"]) if body.get("reps") is not None else 1
        day = date.fromisoformat(str(body.get("date") or date.today().isoformat()))
    except (TypeError, ValueError):
        raise LiftError("Weight, reps and date need to be numbers / a date.") from None
    unit = body.get("unit") or "lb"
    if unit not in ("lb", "kg"):
        raise LiftError("Unit must be lb or kg.")
    low_ok = weight >= 0 if bodyweight_lift else weight > 0
    if not low_ok or weight > (2000 if unit == "lb" else 900) or not 1 <= reps <= 200:
        raise LiftError("That weight or rep count doesn't look right.")
    if day > date.today():
        raise LiftError("That date is in the future.")
    note = str(body.get("note") or "")[:120]
    return {"lift": lift, "weight": round(weight, 2), "unit": unit, "reps": reps, "date": day.isoformat(), "note": note}


def validate_profile(body: dict) -> dict:
    try:
        bw = float(body.get("bodyweight"))
        age = int(body["age"]) if body.get("age") not in (None, "") else None
        height_in = float(body["height_in"]) if body.get("height_in") not in (None, "") else None
    except (TypeError, ValueError):
        raise LiftError("Bodyweight, age and height need to be numbers.") from None
    unit = body.get("unit") or "lb"
    sex = body.get("sex") or "M"
    if unit not in ("lb", "kg") or sex not in ("M", "F"):
        raise LiftError("Unit must be lb/kg and sex M/F.")
    bw_kg = to_kg(bw, unit)
    if not 30 <= bw_kg <= 250 or (age is not None and not 13 <= age <= 100) \
            or (height_in is not None and not 48 <= height_in <= 90):
        raise LiftError("That bodyweight, age or height doesn't look right.")
    return {"bodyweight_kg": round(bw_kg, 2), "sex": sex, "unit": unit, "age": age,
            "height_cm": round(height_in * CM_PER_IN, 1) if height_in else None}


def percentile(value_kg: float, table: list[float]) -> int:
    """table = 99 cut points (p1..p99) -> 0..99, where 0 means below the 1st percentile."""
    return bisect_right(table, value_kg)


def age_class(age: int | None) -> str | None:
    if age is None:
        return None
    label = None
    for low, name in AGE_CLASSES:
        if age >= low:
            label = name
    return label


def competitor_band(standards: dict, sex: str, lift_key: str, bw_kg: float, age_group: str = "all") -> dict | None:
    bands = (standards.get("data", {}).get(sex, {}).get(lift_key, {}).get(age_group) or {})
    if not bands:
        return None
    size = standards.get("band_kg", 5)
    want = int(bw_kg // size * size)
    nearest = min(bands, key=lambda b: abs(int(b) - want))   # outside the covered range, use the closest band
    return {"band": int(nearest), "size": size, "age": age_group, **bands[nearest]}


def _interp(x: float, xs: list[float], ys: list[float]) -> float:
    if x <= xs[0]:
        return ys[0] * max(x, 0) / xs[0] if xs[0] else ys[0]
    for (x0, y0), (x1, y1) in zip(zip(xs, ys), zip(xs[1:], ys[1:])):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return min(99.0, ys[-1] + (x - xs[-1]) / xs[-1] * 20)   # past elite: creep toward 99


def tier(score: float, bw_kg: float, cuts_raw: list[float], sex: str, kind: str = "max") -> dict:
    """score: kg (max/event/weighted_bw, weighted_bw = bodyweight + added) or reps (reps kind)."""
    factor = FEMALE_FACTOR if sex == "F" else 1.0
    cuts = [c * factor for c in cuts_raw] if kind == "reps" else [m * factor * bw_kg for m in cuts_raw]
    idx = bisect_right(cuts, score) - 1        # -1 = not yet at beginner
    nxt = cuts[idx + 1] if idx + 1 < len(cuts) else None
    return {"tier": TIERS[idx] if idx >= 0 else "Getting started", "level": idx + 1,
            "ratio": None if kind == "reps" else round(score / bw_kg, 2),
            "cuts": [round(c, 1) for c in cuts], "cut_unit": "reps" if kind == "reps" else "kg",
            "next": TIERS[idx + 1] if nxt else None, "next_at": round(nxt, 1) if nxt else None,
            "gym_percentile": round(_interp(score, cuts, TIER_PERCENTILES))}


def _score(kind: str, s: dict, bw_kg: float) -> float | None:
    kg = to_kg(s["weight"], s["unit"])
    if kind == "event":
        return kg
    if kind == "reps":
        return float(s["reps"])
    if kind == "weighted_bw":
        return e1rm(bw_kg + kg, s["reps"])
    return e1rm(kg, s["reps"])


def _competitors(standards: dict, sex: str, comp_key: str, bw: float, age: int | None, best: float) -> dict | None:
    rows = {}
    for scope, group in (("age", age_class(age)), ("all", "all")):
        band = competitor_band(standards, sex, comp_key, bw, group) if group else None
        if band:
            rows[scope] = {"percentile": percentile(best, band["p"]), "n": band["n"], "age": band["age"],
                           "band": f"{band['band']}–{band['band'] + band['size']} kg",
                           "median_kg": band["p"][49], "p90_kg": band["p"][89]}
    return rows or None


def summary(state: dict, standards: dict) -> dict:
    """Pure: per-lift bests, PR history and comparisons; newest sets first."""
    profile = {**DEFAULT_PROFILE, **(state.get("profile") or {})}
    bw, sex, age = profile["bodyweight_kg"], profile["sex"], profile.get("age")
    sets = sorted(state.get("sets") or [], key=lambda s: (s["date"], s.get("ts", 0)))
    lifts = []
    for lift_id, (label, kind, comp_key, cuts) in LIFTS.items():
        mine = [s for s in sets if s["lift"] == lift_id]
        history, best, best_set = [], 0.0, None
        for s in mine:
            score = _score(kind, s, bw)
            if score and score > best:
                best, best_set = score, s
                history.append({"date": s["date"], "value": round(score, 1)})
        if not best_set:
            continue
        row = {"id": lift_id, "label": label, "kind": kind, "best": round(best, 1),
               "best_unit": "reps" if kind == "reps" else "kg", "best_set": best_set,
               "prs": history, "sets": len(mine), "last": mine[-1]["date"], "tier": tier(best, bw, cuts, sex, kind)}
        comp = _competitors(standards, sex, comp_key, bw, age, best) if comp_key else None
        if comp:
            row["competitors"] = comp
        lifts.append(row)
    return {"status": "ok", "profile": profile, "lifts": lifts,
            "catalog": [{"id": k, "label": v[0], "kind": v[1]} for k, v in LIFTS.items()],
            "recent": list(reversed(sets))[:25], "total_sets": len(sets),
            "source": standards.get("source", "")}


# ---- storage (Oracle only) ----

def _read() -> dict:
    try:
        return json.loads(LIFTS_FILE.read_text())
    except (OSError, json.JSONDecodeError):
        return {"profile": dict(DEFAULT_PROFILE), "sets": []}


def _write(state: dict) -> None:
    LIFTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = LIFTS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1))
    os.replace(tmp, LIFTS_FILE)


def _standards() -> dict:
    try:
        return json.loads(STANDARDS_FILE.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def current() -> dict:
    return summary(_read(), _standards())


def add_set(body: dict, now_ts: float) -> dict:
    entry = {**validate_set(body), "id": secrets.token_hex(6), "ts": now_ts}
    state = _read()
    if len(state.get("sets", [])) >= MAX_SETS:
        raise LiftError("Set log is full.")
    _write({**state, "sets": [*state.get("sets", []), entry]})
    return current()


def delete_set(set_id: str) -> dict:
    state = _read()
    kept = [s for s in state.get("sets", []) if s["id"] != set_id]
    if len(kept) == len(state.get("sets", [])):
        raise KeyError(set_id)
    _write({**state, "sets": kept})
    return current()


def set_profile(body: dict) -> dict:
    _write({**_read(), "profile": validate_profile(body)})
    return current()
