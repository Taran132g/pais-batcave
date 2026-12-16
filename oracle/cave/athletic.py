"""Athleticism score: one 0-100 number = an estimated percentile vs people your age and sex.

Blends strength (from the lift log) with fitness markers from the Fitbit. Every component says where its
yardstick comes from; none of the general-population tables here are a dataset Taran's numbers were matched
against — they're approximate published norms or Claude's estimates, and the page labels them that way.
"""
from statistics import mean, median

WEIGHTS = {"strength": 0.45, "cardio": 0.30, "resting_hr": 0.15, "activity": 0.10}
RECENT_DAYS = 14
MIN_WEAR_HOURS = 8          # days the band was off longer than this undercount steps, so they're skipped
# Machine and cable stack weights aren't comparable gym to gym (pulley ratios), so they count half
MACHINE_LIFTS = {"pulldown", "row", "pushdown", "incline_smith"}
MACHINE_WEIGHT = 0.5

# Approximate norms for men 20-29 as (value, percentile) anchors.
# VO2 max: in line with ACSM / Cooper Institute tables. Resting HR: common age-banded charts (lower is better).
# Daily steps: rough US-adult distribution from large phone/wearable step studies.
NORMS_M_20S = {
    "cardio": [(32, 5), (35, 10), (40, 25), (44, 50), (48.5, 75), (53, 90), (56, 95), (60, 99)],
    "resting_hr": [(50, 99), (55, 95), (60, 85), (65, 65), (70, 45), (75, 25), (82, 8), (90, 2)],
    "activity": [(2000, 5), (3000, 15), (5000, 45), (7500, 70), (10000, 85), (12500, 93), (15000, 97)],
}
SOURCES = {
    "strength": "Your logged lifts vs gym strength tiers (Claude's estimate of how people who train compare)",
    "cardio": "Fitbit cardio fitness (VO2 max) vs approximate ACSM / Cooper norms for men in their 20s",
    "resting_hr": "Fitbit resting heart rate vs approximate age-banded norms (lower is better)",
    "activity": "Typical daily steps (median of days the band was worn 8+ hours) vs a rough US-adult distribution",
}
LABELS = {"strength": "Strength", "cardio": "Cardio fitness", "resting_hr": "Resting heart rate", "activity": "Daily activity"}
BANDS = [(90, "Elite"), (75, "Very athletic"), (60, "Athletic"), (40, "Average"), (20, "Below average"), (0, "Getting started")]


def norm_percentile(value: float, anchors: list[tuple[float, float]]) -> float:
    """Linear interpolation through (value, percentile) anchors; works for rising or falling scales."""
    pts = sorted(anchors)
    if value <= pts[0][0]:
        return pts[0][1]
    if value >= pts[-1][0]:
        return pts[-1][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= value <= x1:
            return y0 + (y1 - y0) * (value - x0) / (x1 - x0)
    return pts[-1][1]


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _recent(rows: list[dict], key: str) -> float | None:
    vals = [v for r in rows[-RECENT_DAYS:] if (v := _num(r.get(key))) is not None]
    return mean(vals) if vals else None


def _latest(rows: list[dict], key: str) -> float | None:
    return next((v for r in reversed(rows) if (v := _num(r.get(key))) is not None), None)


def _typical_steps(rows: list[dict]) -> float | None:
    """Median recorded steps over recent well-worn days; gap-filled estimates and one huge day would inflate it."""
    vals = [v for r in rows[-RECENT_DAYS:]
            if (v := _num(r.get("steps"))) is not None and (_num(r.get("wear_hours")) or MIN_WEAR_HOURS) >= MIN_WEAR_HOURS]
    return median(vals) if vals else None


def strength_percentile(lift_rows: list[dict]) -> float:
    weights = [(l["tier"]["gym_percentile"], MACHINE_WEIGHT if l.get("id") in MACHINE_LIFTS else 1.0) for l in lift_rows]
    return sum(p * w for p, w in weights) / sum(w for _, w in weights)


def build(gym: dict | None, lifts: dict | None) -> dict:
    """Pure. gym = snapshot["gym"], lifts = lifts.summary(...)."""
    profile = (lifts or {}).get("profile") or {}
    rows = (gym or {}).get("daily") or []
    components = []

    lift_rows = (lifts or {}).get("lifts") or []
    if lift_rows:
        per_lift = sorted(((l["tier"]["gym_percentile"], l["label"]) for l in lift_rows), reverse=True)
        machines = sum(1 for l in lift_rows if l.get("id") in MACHINE_LIFTS)
        note = ", machine lifts count half" if machines else ""
        components.append({"id": "strength", "percentile": round(strength_percentile(lift_rows)),
                           "value": f"{len(per_lift)} lifts{note}", "detail": per_lift})

    norms = NORMS_M_20S if profile.get("sex", "M") == "M" else None   # only men's tables so far
    if norms:
        vo2 = _latest(rows, "vo2max")
        if vo2:
            components.append({"id": "cardio", "percentile": round(norm_percentile(vo2, norms["cardio"])),
                               "value": f"{vo2:.1f} VO2 max"})
        rhr = _recent(rows, "resting_hr")
        if rhr:
            components.append({"id": "resting_hr", "percentile": round(norm_percentile(rhr, norms["resting_hr"])),
                               "value": f"{rhr:.0f} bpm, {RECENT_DAYS}-day average"})
        steps = _typical_steps(rows)
        if steps:
            components.append({"id": "activity", "percentile": round(norm_percentile(steps, norms["activity"])),
                               "value": f"{steps:,.0f} steps a day"})

    if not components:
        return {"status": "awaiting data"}
    total_w = sum(WEIGHTS[c["id"]] for c in components)
    score = round(sum(c["percentile"] * WEIGHTS[c["id"]] for c in components) / total_w)
    for c in components:
        c.update(label=LABELS[c["id"]], source=SOURCES[c["id"]], weight=round(WEIGHTS[c["id"]] / total_w, 2))
    weakest = min(components, key=lambda c: c["percentile"])
    return {
        "status": "ok", "score": score, "band": next(name for cut, name in BANDS if score >= cut),
        "components": components, "weakest": weakest["id"],
        "missing": [LABELS[k] for k in WEIGHTS if k not in {c["id"] for c in components}],
        "age": profile.get("age"), "sex": profile.get("sex", "M"),
    }
