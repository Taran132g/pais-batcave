"""Month-by-month summary for the Gym tab calendar: averages, workouts and a few plain-English lines per month,
each compared with the month before. Words only, no abbreviations (same rule as the Coach's read)."""
import calendar
from datetime import date

from publisher.fitbit_sessions import MIN_WEAR_HOURS, num, steps_value
from publisher.health_panels import clock

THIN_DATA_SHARE = 0.5   # under half the days worn a full day: say the averages are shaky
# [key, plain name, unit, decimals, direction: +1 higher is better, -1 lower is better]
COMPARED = [
    ("sleep_avg", "Sleep", "hours a night", 1, 1),
    ("resting_hr_avg", "Resting heart rate", "beats per minute", 0, -1),
    ("hrv_avg", "Heart rate variability", "milliseconds", 0, 1),
    ("steps_avg", "Steps", "a day", 0, 1),
]


def _avg(values, dp=2):
    vals = [v for v in values if v is not None]
    return round(sum(vals) / len(vals), dp) if vals else None


def _has_reading(row: dict) -> bool:
    return any(num(row.get(k)) for k in ("steps", "sleep_hours", "resting_hr", "wear_hours"))


def _span(month: str, first: date, today: date) -> tuple[date, date]:
    y, m = map(int, month.split("-"))
    start, end = date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
    return max(start, first), min(end, today)


def _stats(month: str, rows: list[dict], sessions: list[dict], first: date, today: date) -> dict:
    start, end = _span(month, first, today)
    days = (end - start).days + 1
    worn = [r for r in rows if (num(r.get("wear_hours")) or 0) >= MIN_WEAR_HOURS]
    trusted = [(r["date"], s) for r in rows if (s := steps_value(r)) is not None]
    best = max(trusted, key=lambda t: t[1], default=None)
    training_days = len({w["date"] for w in sessions})   # the band often splits one gym visit into several sessions
    return {
        "month": month,
        "days": days,
        "days_with_data": sum(1 for r in rows if _has_reading(r)),
        "days_worn": len(worn),
        "steps_avg": _avg([s for _, s in trusted], 0),
        "sleep_avg": _avg([num(r.get("sleep_hours")) for r in rows]),
        "resting_hr_avg": _avg([num(r.get("resting_hr")) for r in rows], 1),
        "hrv_avg": _avg([num(r.get("hrv_ms")) for r in rows], 1),
        "readiness_avg": _avg([num(r.get("readiness")) for r in rows], 0),
        "azm_total": int(sum(num(r.get("active_zone_min")) or 0 for r in rows)),
        "bedtime": clock(_avg([num(r.get("bed_clock")) for r in rows])),
        "wake": clock(_avg([num(r.get("wake_clock")) for r in rows])),
        "workouts": len(sessions),
        "workout_minutes": int(sum(num(w.get("minutes")) or 0 for w in sessions)),
        "training_days": training_days,
        "training_days_per_week": round(training_days / (days / 7), 1) if days else 0,
        "best_steps_day": {"date": best[0], "steps": int(best[1])} if best else None,
    }


def _days(n: int) -> str:
    return f"{n} day" if n == 1 else f"{n} days"


def _month_name(month: str) -> str:
    return calendar.month_name[int(month[5:7])]


def _change_line(cur: dict, prev: dict | None, key: str, name: str, unit: str, dp: int, direction: int) -> str | None:
    value = cur.get(key)
    if value is None:
        return None
    shown = f"{value:,.{dp}f}"
    if not prev or prev.get(key) is None:
        return f"{name}: {shown} {unit}."
    diff = value - prev[key]
    if round(abs(diff), dp) == 0:
        return f"{name}: {shown} {unit}, same as {_month_name(prev['month'])}."
    word = "better" if diff * direction > 0 else "worse"
    return (f"{name}: {shown} {unit}, {'up' if diff > 0 else 'down'} {abs(diff):,.{dp}f} from "
            f"{_month_name(prev['month'])} ({word}).")


def _headline(cur: dict, goals: dict) -> str:
    if not cur["days_with_data"]:
        return "No band data this month yet."
    if cur["days_worn"] < cur["days"] * THIN_DATA_SHARE:
        return "Band mostly off the wrist, so read these numbers loosely."
    target, per_week = goals.get("workouts_per_week") or 4, cur["training_days_per_week"]
    if per_week >= target:
        return f"Hit your training target: trained {per_week:g} days a week."
    return f"Under your training target: trained {per_week:g} of {target} days a week."


def _notes(cur: dict, prev: dict | None) -> list[str]:
    notes = [f"Band worn a full day on {cur['days_worn']} of {cur['days']} days."]
    trained = f"Trained on {_days(cur['training_days'])}, {cur['workout_minutes']:,} minutes in total"
    if prev:
        trained += f" (vs {_days(prev['training_days'])} in {_month_name(prev['month'])})"
    notes.append(trained + ".")
    notes += [line for spec in COMPARED if (line := _change_line(cur, prev, *spec))]
    if cur["bedtime"]:
        notes.append(f"Usually in bed around {cur['bedtime']}" + (f", up around {cur['wake']}." if cur["wake"] else "."))
    return notes


def build(rows: list[dict], sessions: list[dict], goals: dict, today: date | None = None) -> list[dict]:
    """One summary per month with data, oldest first. `sessions` = training sessions (walks already left out)."""
    today = today or date.today()
    dated = [r for r in rows if r.get("date")]
    if not dated:
        return []
    first = date.fromisoformat(min(r["date"] for r in dated)[:10])
    months = sorted({r["date"][:7] for r in dated})
    out, prev = [], None
    for month in months:
        cur = _stats(month, [r for r in dated if r["date"].startswith(month)],
                     [w for w in sessions if w["date"].startswith(month)], first, today)
        # Only compare against a month with enough wear to mean something.
        base = prev if prev and prev["days_worn"] >= prev["days"] * THIN_DATA_SHARE else None
        out.append({**cur, "headline": _headline(cur, goals), "notes": _notes(cur, base),
                    "partial": cur["days"] < calendar.monthrange(int(month[:4]), int(month[5:]))[1]})
        prev = cur
    return out

