from datetime import date, datetime, timezone

import pytest

from oracle.cave import in_play

NOW = datetime(2026, 11, 9, 12, tzinfo=timezone.utc)


def row(company, reached, stage=None, last="2026-11-01T10:00:00+00:00"):
    return {"company": company, "reached": reached, "stage": stage or reached, "last": last, "subject": "s"}


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(in_play, "STATE_FILE", tmp_path / "in_play.json")


def test_defaults_open_rounds_to_invited_and_rejections_to_dead(store):
    rows = in_play.build([row("Gallo", "interview"), row("Akuna Capital", "assessment", "rejected")], today=date(2026, 11, 9))
    by = {r["company"]: r for r in rows}
    assert by["Gallo"]["status"] == "invited" and by["Gallo"]["round"] == "Interview"
    assert by["Akuna Capital"]["status"] == "dead"
    assert by["Gallo"]["days_quiet"] == 8


def test_mark_overrides_gmail_and_survives_rebuild(store):
    in_play.set_mark({"key": "JPMorgan Chase & Co", "status": "waiting", "note": "HireVue sent"}, NOW)
    rows = in_play.build([row("JPMorgan Chase & Co", "interview")])
    assert rows[0]["status"] == "waiting" and rows[0]["note"] == "HireVue sent"


def test_manual_company_shows_up_once(store):
    in_play.add_manual({"company": "  Susquehanna ", "round": "Phone screen"}, NOW)
    rows = in_play.build([row("Susquehanna", "assessment")])
    assert len(rows) == 1 and rows[0]["status"] == "waiting"
    rows = in_play.build([])
    assert rows[0]["company"] == "Susquehanna" and rows[0]["source"] == "manual" and rows[0]["round"] == "Phone screen"


@pytest.mark.parametrize("body", [{"key": "", "status": "waiting"}, {"key": "x", "status": "maybe"}])
def test_bad_marks_rejected(store, body):
    with pytest.raises(in_play.InPlayError):
        in_play.set_mark(body, NOW)


def test_blank_manual_company_rejected(store):
    with pytest.raises(in_play.InPlayError):
        in_play.add_manual({"company": "  !! "}, NOW)
