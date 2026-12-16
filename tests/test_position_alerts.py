import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "oracle"))
from cave import position_alerts as pa  # noqa: E402

LONG = {"symbol": "BTCUSDT", "side": "long", "level": 75000, "kind": "suggested stop", "risk": -50}
SHORT = {"symbol": "SP500", "side": "short", "level": 7600, "kind": "stop", "risk": -100}


def test_fires_once_then_waits_for_rearm():
    send, fired = pa.plan([LONG], {"BTCUSDT": 74900}, set())
    assert [a["symbol"] for a, _ in send] == ["BTCUSDT"] and fired == {"BTCUSDT@75000"}
    send, fired = pa.plan([LONG], {"BTCUSDT": 74000}, fired)        # still below: no repeat
    assert send == [] and fired == {"BTCUSDT@75000"}
    send, fired = pa.plan([LONG], {"BTCUSDT": 75300}, fired)        # +0.4%: not re-armed yet
    assert fired == {"BTCUSDT@75000"}
    send, fired = pa.plan([LONG], {"BTCUSDT": 75900}, fired)        # +1.2%: re-armed
    assert fired == set()


def test_short_crosses_upward_and_missing_price_keeps_state():
    send, fired = pa.plan([SHORT], {"SP500": 7610}, set())
    assert len(send) == 1
    assert pa.plan([SHORT], {}, fired) == ([], fired)


def test_message_says_no_stop_for_suggested_level():
    assert "NO stop set" in pa.message(LONG, 74900) and "Check it filled" in pa.message(SHORT, 7610)
