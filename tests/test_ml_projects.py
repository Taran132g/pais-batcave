import json
from datetime import date

from publisher import ml_projects, project_page


def _doc(**over):
    doc = {
        "id": "sleep-cost", "title": "What's costing you sleep", "status": "active", "updated": "2026-12-21T10:00:00-05:00",
        "milestones": [
            {"name": "Milestone 1", "due": "2027-01-04", "tasks": [{"id": "a", "t": "A", "pct": 100}, {"id": "b", "t": "B", "pct": 50},
                                                                    {"id": "c", "t": "C", "pct": 0}, {"id": "d", "t": "D", "pct": 0}]},
        ],
    }
    doc.update(over)
    return doc


def test_percent_is_mean_of_task_progress():
    out = ml_projects.summarize(_doc(), date(2026, 12, 23))
    assert out["pct"] == 38  # (100 + 50 + 0 + 0) / 4 = 37.5 -> 38
    assert out["milestones"][0]["pct"] == 38
    assert out["days_since_update"] == 2


def test_task_pct_is_clamped():
    doc = _doc(milestones=[{"name": "M1", "tasks": [{"pct": 150}, {"pct": -20}]}])
    out = ml_projects.summarize(doc, date(2026, 12, 21))
    assert [t["pct"] for t in out["milestones"][0]["tasks"]] == [100, 0]
    assert out["pct"] == 50


def test_current_milestone_is_first_unfinished():
    doc = _doc(milestones=[{"name": "M1", "tasks": [{"pct": 100}]}, {"name": "M2", "tasks": [{"pct": 20}]}])
    out = ml_projects.summarize(doc, date(2026, 12, 21))
    assert out["milestone_index"] == 1
    assert out["pct"] == 60


def test_unknown_status_falls_back_to_active_and_no_milestones_is_zero():
    out = ml_projects.summarize({"id": "x", "status": "weird"}, date(2026, 12, 21))
    assert out["status"] == "active" and out["pct"] == 0 and out["milestones"] == []


def test_build_reports_missing_and_broken_files(tmp_path):
    good = tmp_path / "good"
    good.mkdir()
    (good / "progress.json").write_text(json.dumps(_doc()))
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "progress.json").write_text("{not json")
    out = ml_projects.build([str(good), str(broken), str(tmp_path / "nope")], date(2026, 12, 21))
    assert [p["status"] for p in out["projects"]] == ["active", "unreadable", "missing"]
    assert out["active_avg_pct"] == 38


def test_planned_projects_do_not_count_in_active_average(tmp_path):
    a = tmp_path / "a"
    a.mkdir()
    (a / "progress.json").write_text(json.dumps(_doc()))
    p = tmp_path / "p"
    p.mkdir()
    (p / "progress.json").write_text(json.dumps(_doc(id="flaky", status="planned",
                                                     milestones=[{"name": "Build", "tasks": [{"pct": 0}]}])))
    out = ml_projects.build([str(a), str(p)], date(2026, 12, 21))
    assert out["active_avg_pct"] == 38


# ---- project pages (page.json next to progress.json) ----

def _page(**over):
    page = {
        "tagline": "One line", "what": ["What it is"], "why_you": ["Why it matters"],
        "findings": [{"head": "A", "body": "B", "confidence": "solid"}],
        "charts": [{"kind": "bars", "title": "T", "unit": "h", "items": [{"label": "x", "value": 1.5, "lo": 1, "hi": 2}]}],
        "how": [{"step": "S", "detail": "D"}], "career": "Say this", "limits": ["L"], "next": ["N"],
        "need_from_you": [], "updated": "2026-12-21",
    }
    page.update(over)
    return page


def test_page_is_attached_to_its_project(tmp_path):
    (tmp_path / "progress.json").write_text(json.dumps(_doc()))
    (tmp_path / "page.json").write_text(json.dumps(_page()))
    out = ml_projects.build([str(tmp_path)], date(2026, 12, 21))
    page = out["projects"][0]["page"]
    assert page["tagline"] == "One line"
    assert page["charts"][0]["items"] == [{"label": "x", "value": 1.5, "lo": 1, "hi": 2}]


def test_project_without_page_or_with_broken_page_still_reports_progress(tmp_path):
    (tmp_path / "progress.json").write_text(json.dumps(_doc()))
    assert ml_projects.build([str(tmp_path)], date(2026, 12, 21))["projects"][0]["page"] is None
    (tmp_path / "page.json").write_text("{not json")
    out = ml_projects.build([str(tmp_path)], date(2026, 12, 21))["projects"][0]
    assert out["pct"] == 38 and out["page"] is None


def test_page_drops_unknown_keys_and_unusable_charts():
    out = project_page.clean_page(_page(
        secret_notes="do not publish",
        findings=[{"head": "A", "body": "B", "confidence": "certain"}, {"body": "no head"}, "text"],
        charts=[
            {"kind": "pie", "title": "nope", "items": [{"label": "x", "value": 1}]},
            {"kind": "bars", "title": "empty", "items": []},
            {"kind": "trend", "title": "ok", "photo": "face.jpg", "points": [
                {"date": "2026-12-01", "value": 2}, {"date": "not a date", "value": 3}, {"date": "2026-11-01", "value": 1, "approx": True},
                {"date": "2026-12-02", "value": "high"}, {"date": "2026-12-03", "value": float("nan")}]},
            {"kind": "groups", "title": "g", "groups": ["Sep", "Oct"], "series": [{"label": "School", "values": [1, 2]}, {"label": "bad", "values": [1]}]},
        ]))
    assert "secret_notes" not in out
    assert out["findings"] == [{"head": "A", "body": "B", "confidence": "rough"}]
    assert [c["title"] for c in out["charts"]] == ["ok", "g"]
    trend, groups = out["charts"]
    assert "photo" not in trend
    assert [p["date"] for p in trend["points"]] == ["2026-11-01", "2026-12-01"]  # sorted, bad ones dropped
    assert trend["points"][0]["approx"] is True
    assert groups["series"] == [{"label": "School", "values": [1, 2]}]


def test_page_that_is_not_an_object_is_ignored():
    assert project_page.clean_page(["x"]) is None


# ---- the "face" block (skin tracker's 3D model) ----

def _face(**over):
    regions = {"forehead": [1, None], "nose": [None, None], "ear": [1, 2], "cheek_left": [1]}
    face = {
        "photos": [{"date": "2026-05-17", "approx": True, "file": "x.jpg"}, {"date": "2026-12-21"}],
        "measures": {
            "spots": {"unit": "per 10 cm²", "whole": [0.5, 1.5], "regions": regions, "swing": [0, 2], "verdict": "Can't tell."},
            "beauty": {"whole": [1, 2]},
            "shine": {"unit": "%", "whole": [1], "regions": {}},
        },
        "spot_map": [[0, 0.5, 0.25, 2.0], [5, 0.5, 0.5, 2.0], [1, 1.5, 0.5, 2.0], [1, 0.4, "x", 1], "bad"],
        "shape": {"cheek": [101, 99], "jaw": [100, None], "index": [100.5, 99], "swing": [97, 103], "verdict": "Can't tell."},
        "weights": [{"date": "2026-10-22", "lb": 155}, {"date": "soon", "lb": 150}],
        "body_fat": {"ranges": [{"label": "Formula", "lo": 11, "hi": 20}, {"label": "One number", "lo": 15}], "verdict": "Wide."},
        "routine": [{"date": "2026-12-22", "label": "Day 0 photos", "until": "later"}, {"date": "2026-12-24"},
                    {"date": "2027-01-07", "until": "2027-02-04", "label": "Can look worse first"}],
        "products": [{"name": "Differin", "when": "Nights", "days": ["Mon", "Someday"], "regions": ["forehead", "ear"],
                      "measures": ["spots", "beauty"], "note": "Slow.", "starts": "2026-12-24"}, {"when": "no name"}],
        "region_notes": {"forehead": "Clear view.", "ear": "Not measured."},
        "weekly_from": "2026-12-27",
        "landmarks": [[1, 2, 3]],
    }
    face.update(over)
    return face


def test_face_block_keeps_known_numbers_and_drops_everything_else():
    face = project_page.clean_page(_page(face=_face()))["face"]
    assert face["photos"] == [{"date": "2026-05-17", "approx": True}, {"date": "2026-12-21"}]
    assert "landmarks" not in face
    assert list(face["measures"]) == ["spots"]  # unknown measure and wrong-length series are gone
    spots = face["measures"]["spots"]
    assert spots["regions"] == {"forehead": [1, None]}  # all-empty, unknown and wrong-length regions are gone
    assert spots["whole"] == [0.5, 1.5] and spots["swing"] == [0, 2] and spots["verdict"] == "Can't tell."
    assert face["spot_map"] == [[0, 0.5, 0.25, 2.0]]
    assert face["shape"]["jaw"] == [100, None]
    assert face["weights"] == [{"date": "2026-10-22", "lb": 155}]
    assert face["body_fat"] == {"ranges": [{"label": "Formula", "lo": 11, "hi": 20}], "verdict": "Wide."}
    assert face["routine"] == [{"date": "2026-12-22", "label": "Day 0 photos"},
                               {"date": "2027-01-07", "label": "Can look worse first", "until": "2027-02-04"}]
    assert face["products"] == [{"name": "Differin", "when": "Nights", "note": "Slow.", "starts": "2026-12-24",
                                 "days": ["Mon"], "regions": ["forehead"], "measures": ["spots"]}]
    assert face["region_notes"] == {"forehead": "Clear view."}
    assert face["weekly_from"] == "2026-12-27"


def test_face_block_is_none_without_photos_or_measures():
    assert project_page.clean_page(_page())["face"] is None
    assert project_page.clean_page(_page(face=_face(photos=[])))["face"] is None
    assert project_page.clean_page(_page(face=_face(photos=[{"date": "nope"}, {"date": "2026-12-21"}])))["face"] is None
    assert project_page.clean_page(_page(face=_face(measures={})))["face"] is None


def test_face_block_survives_missing_optional_parts():
    face = project_page.clean_page(_page(face={k: _face()[k] for k in ("photos", "measures")}))["face"]
    assert face["shape"] is None and face["body_fat"] is None and face["weekly_from"] == ""
    assert face["spot_map"] == face["weights"] == face["routine"] == face["products"] == []


CELLS = 4


def _likeness(**over):
    drawn = {
        "shape": [0, 100, -200] * 468, "irises": [[0.34, 0.38, 0.03, 0.03], [0.65, 0.38, 0.03, 0.03]],
        "tones": {"skin": "#bd8a74", "hair": "#4a3732", "lips": "#874b49", "iris": "#3b3031", "photo": "face.jpg"},
        "grid": CELLS, "hair": "0" * 15 + "z", "red": ["-" * 16, None], "shine": ["0" * 16, "a" * 16], "beard": [0.4, None],
        "texture_image": "data:image/png;base64,AAAA",
    }
    return drawn | over


def _drawn(**over):
    return project_page.clean_page(_page(face=_face(likeness=_likeness(**over))))["face"]["likeness"]


def test_drawn_face_keeps_only_shape_tones_and_coarse_grids():
    drawn, given = _drawn(), _likeness()
    assert set(drawn) == {"shape", "irises", "tones", "grid", "hair", "red", "shine", "beard"}
    assert set(drawn["tones"]) == {"skin", "hair", "lips", "iris"}
    assert all(drawn[k] == given[k] for k in ("shape", "irises", "grid", "hair", "red", "shine", "beard"))


def test_drawn_face_is_dropped_whole_when_any_part_is_off():
    assert project_page.clean_page(_page(face=_face()))["face"]["likeness"] is None
    bad = [{"shape": [0] * 1403}, {"shape": [0.5] * 1404}, {"shape": [99999] * 1404}, {"irises": [[0.3, 0.3, 0.03, 0.03]]},
           {"irises": [[0.3, 0.3, 0.03, 0], [0.6, 0.3, 0.03, 0.03]]}, {"tones": {"skin": "#bd8a74"}},
           {"tones": {**_likeness()["tones"], "hair": "url(x)"}}, {"grid": 400}, {"hair": "0" * 15}, {"hair": "0" * 15 + "!"},
           {"hair": "0" * 15 + "-"}, {"red": ["-" * 16]}, {"red": [None, None]}, {"shine": ["0" * 16, "a" * 15]}, {"beard": [0.4]}, {"beard": [0.4, 2]}]
    for change in bad:
        assert _drawn(**change) is None, change
