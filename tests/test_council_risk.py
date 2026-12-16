from publisher import council_risk as r

POS = [
    {"symbol": "BTCUSDT", "account": "futures", "side": "long", "qty": 0.1, "entry": 80000, "mark": 76000, "sl": None,
     "asset_class": "crypto"},
    {"symbol": "COIN", "account": "cfd", "side": "long", "qty": 0.15, "entry": 143.31, "mark": 136.36, "sl": None,
     "asset_class": "stock"},
    {"symbol": "CLUSDT", "account": "futures", "side": "long", "qty": 9.6, "entry": 104.16, "mark": 91.38, "sl": 85.0,
     "asset_class": "commodity"},
]
WATCH = {"items": [{"ticker": "BTC-USD", "yubit": "BTCUSDT", "last": 76000, "zone_a": 75000, "zone_b": 73000, "invalid": 71000},
                   {"ticker": "COIN", "yubit": "COINUSDT / COIN CFD", "zone_a": 140, "zone_b": 130, "invalid": 120}]}


def test_base_normalizes_yubit_symbols():
    assert [r.base(s) for s in ("BTCUSDT", "XAUUSD.s", "CLUSDT", "COIN", "SPX")] == ["BTC", "XAU", "CL", "COIN", "SP500"]


def test_cfd_lot_is_100_shares_except_sp500():
    assert r.dollars_per_unit(POS[1]) == 15.0
    assert r.contract({"symbol": "SP500", "account": "cfd"}) == 1


def test_stops_suggest_first_watch_level_below_mark_and_price_the_risk():
    rows = {x["base"]: x for x in r.stops(POS, r.watch_levels(WATCH))}
    assert rows["BTC"]["suggested"] == 75000 and rows["BTC"]["risk_from_mark"] == -100.0
    assert rows["COIN"]["suggested"] == 130            # Zone A 140 is above the mark
    assert rows["CL"]["stop"] == 85.0 and rows["CL"]["suggested"] is None
    assert [a["kind"] for a in r.alerts(list(rows.values()))] == ["suggested stop", "suggested stop", "stop"]


def test_scenarios_move_crypto_and_crypto_stocks_with_btc_only():
    snap = {"positions": POS, "futures": {"equity": 800}, "cfd": {"equity": 700, "margin": 100}}
    sc = r.scenarios(snap, r.watch_levels(WATCH))
    ten = next(x for x in sc["rows"] if x["drop_pct"] == 10)
    assert ten["pnl"] == round(-760 - 0.15 * 100 * 13.636, 2)    # oil unchanged
    assert ten["futures_equity"] == 40.0 and not ten["futures_liquidated"]
    assert sc["futures_liq_drop_pct"] and 10 < sc["futures_liq_drop_pct"] < 11
    assert any(x.get("label") == "Watchlist Zone A" for x in sc["rows"])


def test_copied_attribution():
    closed = [{"symbol": "BTCUSDT", "side": "long", "net_pnl": 50, "opened_at": "2026-11-01T10:00:00Z", "closed_at": "2026-11-01T12:00:00Z"},
              {"symbol": "ETHUSDT", "side": "long", "net_pnl": -20, "opened_at": "2026-11-02T10:00:00Z", "closed_at": "2026-11-02T12:00:00Z"}]
    calls = [{"trader": "A", "asset": "BTC", "side": "long", "date": "2026-11-01T02:00:00+00:00"},
             {"trader": "B", "asset": "BTC", "side": "short", "date": "2026-11-01T02:00:00+00:00"},
             {"trader": "C", "asset": "ETH", "side": "long", "date": "2026-10-30T00:00:00+00:00"}]   # >24h before
    assert r.copied(closed, calls) == {"A": {"trades": 1, "won": 1, "net": 50.0}}
