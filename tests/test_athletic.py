import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "oracle"))

from cave import athletic  # noqa: E402


def _lift(label, pct):
    return {"label": label, "tier": {"gym_percentile": pct}}


def test_norm_percentile_handles_falling_scale():
    assert athletic.norm_percentile(65, athletic.NORMS_M_20S["resting_hr"]) == 65
    assert athletic.norm_percentile(67.5, athletic.NORMS_M_20S["resting_hr"]) == 55
    assert athletic.norm_percentile(30, athletic.NORMS_M_20S["cardio"]) == 5


def test_score_blends_components_with_weights():
    gym = {"daily": [{"vo2max": 44, "resting_hr": 70, "steps": 5000, "wear_hours": 12}]}
    lifts = {"profile": {"sex": "M", "age": 20}, "lifts": [_lift("Deadlift", 40), _lift("Pull-ups", 80)]}
    out = athletic.build(gym, lifts)
    by = {c["id"]: c["percentile"] for c in out["components"]}
    assert by == {"strength": 60, "cardio": 50, "resting_hr": 45, "activity": 45}
    assert out["score"] == round(60 * .45 + 50 * .30 + 45 * .15 + 45 * .10)   # 53
    assert out["band"] == "Average" and out["weakest"] in ("resting_hr", "activity")


def test_missing_parts_reweight_and_are_listed():
    out = athletic.build({"daily": []}, {"profile": {"sex": "M"}, "lifts": [_lift("Deadlift", 70)]})
    assert out["score"] == 70 and out["components"][0]["weight"] == 1.0
    assert "Cardio fitness" in out["missing"]


def test_awaiting_when_nothing_known():
    assert athletic.build(None, None)["status"] == "awaiting data"


def test_machine_lifts_count_half_and_low_wear_days_skipped():
    lifts = {"profile": {"sex": "M"}, "lifts": [{"id": "deadlift", "label": "Deadlift", "tier": {"gym_percentile": 30}},
                                              {"id": "row", "label": "Row", "tier": {"gym_percentile": 90}}]}
    assert athletic.strength_percentile(lifts["lifts"]) == 50              # (30 + 90 * 0.5) / 1.5
    rows = [{"steps": 9000, "wear_hours": 12}, {"steps": 25000, "wear_hours": 15}, {"steps": 8000, "wear_hours": 9},
            {"steps": 900, "wear_hours": 2}]
    assert athletic._typical_steps(rows) == 9000                             # median, 2-hour day dropped
