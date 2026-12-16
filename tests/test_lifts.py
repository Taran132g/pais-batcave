import sys
from pathlib import Path

import pyotp
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "oracle"))

from cave import app as cave_app  # noqa: E402
from cave import config as cave_config  # noqa: E402
from cave import lifts  # noqa: E402
from cave.auth import Authenticator  # noqa: E402

SECRET = pyotp.random_base32()
STANDARDS = {"band_kg": 5, "data": {"M": {"bench": {
    "all": {"65": {"n": 900, "p": [60 + i * 0.5 for i in range(99)]},
            "70": {"n": 1000, "p": [70 + i for i in range(99)]}},
    "20-23": {"70": {"n": 300, "p": [80 + i for i in range(99)]}},
}}}}


def _set(lift, weight, reps, day="2026-10-20", unit="kg"):
    return {"lift": lift, "weight": weight, "reps": reps, "unit": unit, "date": day, "id": f"{lift}{weight}{reps}{day}"}


def test_e1rm_single_is_the_weight_and_high_reps_are_ignored():
    assert lifts.e1rm(100, 1) == 100
    assert lifts.e1rm(100, 5) == pytest.approx(116.67, abs=0.01)
    assert lifts.e1rm(100, 20) is None


def test_percentile_bounds():
    table = [float(i) for i in range(1, 100)]
    assert lifts.percentile(0.5, table) == 0
    assert lifts.percentile(50, table) == 50
    assert lifts.percentile(500, table) == 99


def test_summary_tracks_prs_competitor_percentile_and_tier():
    state = {"profile": {"bodyweight_kg": 71, "sex": "M", "unit": "kg", "age": 20},
             "sets": [_set("bench", 80, 5, "2026-10-01"), _set("bench", 85, 1, "2026-10-08"), _set("bench", 90, 3, "2026-10-15")]}
    out = lifts.summary(state, STANDARDS)
    bench = out["lifts"][0]
    assert [p["value"] for p in bench["prs"]] == [93.3, 99.0]       # 85x1 isn't a PR over 80x5 (e1RM 93.3)
    assert bench["best"] == 99.0
    assert bench["competitors"]["all"]["band"] == "70–75 kg"
    assert bench["competitors"]["all"]["percentile"] == 30           # 99 kg sits above p29 (98) .. p30 (99)
    assert bench["competitors"]["age"]["percentile"] == 20 and bench["competitors"]["age"]["age"] == "20-23"
    assert bench["tier"]["tier"] == "Intermediate" and bench["tier"]["next"] == "Advanced"   # 1.39x bodyweight


def test_events_rated_by_top_weight_and_no_competitor_data():
    state = {"profile": {"bodyweight_kg": 70, "sex": "M"}, "sets": [_set("yoke", 160, 1), _set("yoke", 150, 3, "2026-10-21")]}
    yoke = lifts.summary(state, STANDARDS)["lifts"][0]
    assert yoke["best"] == 160 and "competitors" not in yoke
    assert yoke["tier"]["tier"] == "Novice"        # 160 kg = 2.29x bodyweight; novice starts at 2.25x

def test_tier_cut_points_scale_with_bodyweight_and_sex():
    male = lifts.tier(140, 70, [1.0, 1.5, 2.0, 2.5, 3.0], "M")
    female = lifts.tier(140, 70, [1.0, 1.5, 2.0, 2.5, 3.0], "F")
    assert male["tier"] == "Intermediate" and male["ratio"] == 2.0
    assert female["level"] > male["level"]


def test_bodyweight_lifts_pullups_by_reps_dips_by_total_load():
    state = {"profile": {"bodyweight_kg": 70, "sex": "M"},
             "sets": [_set("pullup", 0, 20), {**_set("dip", 25, 1, unit="lb"), "id": "d"}]}
    out = {l["id"]: l for l in lifts.summary(state, STANDARDS)["lifts"]}
    assert out["pullup"]["best"] == 20 and out["pullup"]["tier"]["tier"] == "Advanced"
    assert out["dip"]["best"] == pytest.approx(81.3, abs=0.1)        # 70 kg body + 11.3 kg added
    assert out["dip"]["tier"]["tier"] == "Novice"


def test_gym_percentile_interpolates_between_tier_cuts():
    t = lifts.tier(1.75 * 70, 70, [1.0, 1.5, 2.0, 2.5, 3.0], "M")   # halfway Novice -> Intermediate
    assert t["gym_percentile"] == 42


def test_age_class_mapping():
    assert lifts.age_class(20) == "20-23" and lifts.age_class(19) == "18-19" and lifts.age_class(None) is None


def test_validation_rejects_bad_input():
    for bad in ({"lift": "curl", "weight": 50}, {"lift": "bench", "weight": -5},
                {"lift": "bench", "weight": 100, "reps": 0}, {"lift": "bench", "weight": 100, "date": "2099-01-01"}):
        with pytest.raises(lifts.LiftError):
            lifts.validate_set(bad)


@pytest.fixture
def client(monkeypatch, tmp_path):
    snap = tmp_path / "snapshot.json"
    snap.write_text("{}")
    std = tmp_path / "standards.json"
    std.write_text('{"band_kg": 5, "data": {}}')
    monkeypatch.setattr(cave_config, "SNAPSHOT_FILE", snap)
    monkeypatch.setattr(lifts, "LIFTS_FILE", tmp_path / "lifts.json")
    monkeypatch.setattr(lifts, "STANDARDS_FILE", std)
    monkeypatch.setattr(cave_app, "auth", Authenticator(totp_secret=SECRET, key=b"c" * 32))
    c = TestClient(cave_app.app, base_url="https://testserver")
    ok = c.post("/login", json={"code": pyotp.TOTP(SECRET).now()})
    c.cookies.set("pais_session", ok.cookies.get("pais_session"))
    return c


def test_api_log_delete_and_profile(client):
    body = client.post("/lifts/sets", json={"lift": "deadlift", "weight": 315, "reps": 3, "unit": "lb"}).json()
    assert body["total_sets"] == 1 and body["lifts"][0]["id"] == "deadlift"
    set_id = body["recent"][0]["id"]
    prof = client.post("/lifts/profile", json={"bodyweight": 160, "unit": "lb", "sex": "M", "age": 20, "height_in": 69}).json()
    assert prof["profile"]["bodyweight_kg"] == 72.57 and prof["profile"]["height_cm"] == 175.3
    assert prof["athletic"]["status"] == "ok"
    assert client.get("/snapshot").json()["lifts"]["total_sets"] == 1
    assert client.delete(f"/lifts/sets/{set_id}").json()["total_sets"] == 0
    assert client.delete(f"/lifts/sets/{set_id}").status_code == 404
    assert client.post("/lifts/sets", json={"lift": "deadlift", "weight": "lots"}).status_code == 422


def test_api_requires_login(client):
    client.cookies.clear()
    assert client.post("/lifts/sets", json={"lift": "bench", "weight": 100}).status_code == 401
