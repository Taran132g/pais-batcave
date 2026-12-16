import json

from publisher import council


def _write(tmp, name, obj):
    (tmp / name).write_text(json.dumps(obj) if not isinstance(obj, str) else obj)


def test_build_without_roster_is_none(tmp_path):
    assert council.build(tmp_path, tmp_path / "missing.json") == {"status": "none"}


def test_build_falls_back_to_priors_before_first_ranking(tmp_path):
    _write(tmp_path, "traders.json", [{"name": "Dr", "chat_id": 1, "weight": 3}, {"name": "B", "chat_id": 2}])
    out = council.build(tmp_path, tmp_path / "traders.json", closed=[], yubit={}, watchlist={})
    assert out["ranked"] is False and out["stances"] == {}
    assert [r["name"] for r in out["ranking"]] == ["Dr", "B"] and out["ranking"][0]["weight"] == 0.75


def test_build_uses_council_ranking(tmp_path):
    _write(tmp_path, "traders.json", [{"name": "Dr", "chat_id": 1}])
    _write(tmp_path, "council.json", {"generated_at": "x", "traders": [{"name": "Dr", "weight": 1}]})
    out = council.build(tmp_path, tmp_path / "traders.json", closed=[], yubit={}, watchlist={})
    assert out["ranked"] and out["ranking_at"] == "x"
    assert {"me", "copied", "stops", "alerts", "scenarios", "stances"} <= set(out) and "calls" not in out


def test_market_of_maps_yubit_symbols():
    assert [council.market_of(s) for s in ("BTCUSDT", "ETH", "XAUUSD.s", "CLUSDT", "SP500", "COHRUSDT", "XPLUSDT")] \
        == ["BTC", "ETH", "Gold", "Oil", "Indices", "Stocks", "Alts"]


def test_stances_average_recent_calls_by_confidence():
    from datetime import datetime, timezone
    now = datetime(2026, 11, 5, tzinfo=timezone.utc)
    calls = [{"trader": "A", "asset": "BTC", "side": "long", "confidence": 1.0, "date": "2026-11-04T00:00:00+00:00"},
             {"trader": "A", "asset": "BTC", "side": "short", "confidence": 0.5, "date": "2026-11-03T00:00:00+00:00"},
             {"trader": "B", "asset": "ETH", "side": "short", "confidence": 0.8, "date": "2026-11-04T00:00:00+00:00"},
             {"trader": "C", "asset": "BTC", "side": "long", "confidence": 1.0, "date": "2026-09-01T00:00:00+00:00"}]
    assert council.stances(calls, now) == {"BTC": {"A": 0.25}, "ETH": {"B": -0.8}}


def test_debates_newest_first_and_trimmed(tmp_path):
    _write(tmp_path, "traders.json", [{"name": "Dr", "chat_id": 1}])
    (tmp_path / "debates").mkdir()
    for i in (1, 2):
        _write(tmp_path / "debates", f"2026110{i}-0000-BTC.json",
               {"id": f"d{i}", "asset": "BTC", "consensus": 0.5, "voices": [{"trader": "A", "weight": 0.1}, {"trader": "B", "weight": 0.4}],
                "news": {"headlines": [{"title": str(n)} for n in range(10)]}})
    _write(tmp_path, "debate_backtest.json", {"n": 3, "rows": [1, 2, 3]})
    out = council.build(tmp_path, tmp_path / "traders.json", closed=[], yubit={}, watchlist={})
    assert [d["id"] for d in out["debates"]] == ["d2", "d1"]
    assert out["debates"][0]["voices"][0]["trader"] == "B" and len(out["debates"][0]["news"]["headlines"]) == 6
    assert out["debate_backtest"] == {"n": 3}


def test_brief_included_when_present(tmp_path):
    _write(tmp_path, "traders.json", [{"name": "Dr", "chat_id": 1}])
    assert council.build(tmp_path, tmp_path / "traders.json", closed=[], yubit={}, watchlist={})["brief"] is None
    _write(tmp_path, "brief_state.json", {"last_brief": "2026-11-06T13:00:00+00:00", "last_brief_text": "🆕 WHAT'S NEW\nx", "last_brief_posts": 4})
    b = council.build(tmp_path, tmp_path / "traders.json", closed=[], yubit={}, watchlist={})["brief"]
    assert b["posts"] == 4 and b["text"].startswith("🆕")
