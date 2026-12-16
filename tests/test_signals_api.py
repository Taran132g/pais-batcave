import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "oracle"))
from cave import signals as sg  # noqa: E402


@pytest.fixture
def files(tmp_path):
    sig = tmp_path / "signals.jsonl"
    rows = [{"id": "-1_1", "trader": "Dr", "date": "2026-11-05T01:00:00+00:00", "kind": "new_trade", "asset": "BTC",
             "side": "long", "entry": 76000, "stop": 74500},
            {"id": "-1_2", "trader": "Nero", "date": "2026-11-06T01:00:00+00:00", "kind": "position_update", "asset": "ETH"}]
    sig.write_text("\n".join(json.dumps(r) for r in rows) + "\nbad\n")
    return sig, tmp_path / "taken.json"


def test_listing_newest_first_with_no_decisions(files):
    out = sg.listing(*files, files[1].with_name("req.json"))
    assert [s["id"] for s in out["signals"]] == ["-1_2", "-1_1"] and out["taken"] == []


def test_take_defaults_to_the_call_and_overrides(files):
    out = sg.decide("-1_1", {"entry": "75900", "size": "0.01", "note": "half size"}, 1.0, "open", *files)
    t = out["taken"][0]
    assert t["entry"] == 75900 and t["stop"] == 74500 and t["size"] == 0.01 and t["side"] == "long"
    assert out["signals"][1]["decision"]["status"] == "open"


def test_dismiss_replaces_take_and_bad_input(files):
    sg.decide("-1_1", {}, 1.0, "open", *files)
    out = sg.decide("-1_1", {}, 2.0, "dismissed", *files)
    assert out["taken"] == [] and out["signals"][1]["decision"]["status"] == "dismissed"
    with pytest.raises(sg.SignalError):
        sg.decide("-1_1", {"entry": "abc"}, 3.0, "open", *files)
    with pytest.raises(KeyError):
        sg.decide("nope", {}, 3.0, "open", *files)


def test_request_debate_flags_signal(files):
    req = files[1].with_name("req.json")
    out = sg.request_debate("-1_1", 5.0, *files, req)
    assert [s["debate_requested"] for s in out["signals"]] == [False, True]
    with pytest.raises(KeyError):
        sg.request_debate("nope", 5.0, *files, req)
