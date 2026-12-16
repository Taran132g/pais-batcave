import re
from datetime import date

from publisher import gym, gym_months

GOALS = {"workouts_per_week": 4, "active_zone_min_per_week": 150, "steps_per_day": 10000, "sleep_hours": 7.5}
ABBREVIATIONS = re.compile(r"\b(HRV|RHR|HR|bpm|AZM|SpO2|RMSSD|VO2|ms|min|h|hrs?)\b")


def _row(day, steps=10000, sleep=7.5, rhr=60, hrv=90, wear=14, bed=24.5, wake=8.5):
    return {"date": day, "steps": str(steps), "sleep_hours": str(sleep), "resting_hr": str(rhr), "hrv_ms": str(hrv),
            "wear_hours": str(wear), "bed_clock": str(bed), "wake_clock": str(wake), "active_zone_min": "30"}


def _session(day, minutes=60):
    return {"date": day, "start": "10:00", "activity": "Strength training", "minutes": str(minutes), "source": "detected"}


def test_one_summary_per_month_with_change_vs_previous():
    rows = [_row(f"2026-10-{d:02d}", sleep=7) for d in range(1, 32)] + \
           [_row(f"2026-11-{d:02d}", sleep=8, rhr=58) for d in range(1, 31)]
    sessions = [_session(f"2026-10-{d:02d}") for d in range(1, 21)] + [_session("2026-11-03")]
    out = gym_months.build(rows, sessions, GOALS, today=date(2026, 12, 6))
    assert [m["month"] for m in out] == ["2026-10", "2026-11"]
    oct_, nov = out
    assert oct_["training_days"] == 20 and oct_["days_worn"] == 31 and not oct_["partial"]
    assert oct_["headline"].startswith("Hit your training target")
    assert nov["headline"].startswith("Under your training target")
    assert "Sleep: 8.0 hours a night, up 1.0 from October (better)." in nov["notes"]
    assert "Resting heart rate: 58 beats per minute, down 2 from October (better)." in nov["notes"]
    assert "Trained on 1 day, 60 minutes in total (vs 20 days in October)." in nov["notes"]


def test_several_sessions_on_one_day_count_as_one_training_day():
    rows = [_row(f"2026-11-{d:02d}") for d in range(1, 8)]
    sessions = [_session("2026-11-02"), _session("2026-11-02", 20), _session("2026-11-04")]
    nov = gym_months.build(rows, sessions, GOALS, today=date(2026, 11, 7))[0]
    assert nov["workouts"] == 3 and nov["training_days"] == 2 and nov["training_days_per_week"] == 2.0
    assert nov["workout_minutes"] == 140


def test_current_month_counts_only_days_so_far_and_flags_thin_wear():
    rows = [_row("2026-12-01", wear=0.8), _row("2026-12-02", wear=0, steps=0)]
    out = gym_months.build(rows, [], GOALS, today=date(2026, 12, 6))
    dec = out[0]
    assert dec["days"] == 6 and dec["partial"] and dec["days_worn"] == 0
    assert dec["steps_avg"] is None   # band off too long for steps to count
    assert dec["headline"].startswith("Band mostly off")


def test_thin_month_is_not_used_as_comparison():
    rows = [_row("2026-11-01")] + [_row(f"2026-12-{d:02d}") for d in range(1, 6)]
    out = gym_months.build(rows, [], GOALS, today=date(2026, 12, 5))
    assert not any("from November" in n for n in out[1]["notes"])


def test_month_text_has_no_abbreviations():
    rows = [_row(f"2026-10-{d:02d}") for d in range(1, 32)] + [_row(f"2026-11-{d:02d}", hrv=70) for d in range(1, 31)]
    for m in gym_months.build(rows, [_session("2026-11-02")], GOALS, today=date(2026, 12, 6)):
        for text in [m["headline"], *m["notes"]]:
            assert not ABBREVIATIONS.search(text), text


def test_gym_snapshot_includes_months_and_every_day():
    rows = [_row(f"2026-10-{d:02d}") for d in range(1, 32)] + [_row(f"2026-11-{d:02d}") for d in range(1, 31)] + \
           [_row(f"2026-12-{d:02d}") for d in range(1, 7)] + [_row(f"2026-09-{d:02d}") for d in range(6, 31)]
    rows.sort(key=lambda r: r["date"])
    out = gym.build(rows, [], GOALS, today=date(2026, 12, 6))
    assert len(out["daily"]) == len(rows)
    assert [m["month"] for m in out["months"]] == ["2026-09", "2026-10", "2026-11", "2026-12"]
