"""Trader signals for the Council tab: list them, take one (logs the trade), or dismiss it.

Signals are written by the trader watcher (~/agentic-os/trader_watch, same box) to
signals.jsonl. Taken / dismissed state lives here in data/taken_trades.json and is also
read back by the watcher, so updates to a taken trade count as "your position" alerts.
"""
import json
import time
from pathlib import Path

from . import config

SIGNALS_FILE = Path.home() / "agentic-os/data/trader_watch/signals.jsonl"
TAKEN_FILE = config.ROOT / "data/taken_trades.json"
REQUESTS_FILE = config.ROOT / "data/debate_requests.json"   # read by Claude when Taran asks for a debate
LIST_LIMIT = 60


class SignalError(ValueError):
    pass


def _signals(path: Path = SIGNALS_FILE) -> list[dict]:
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def _decisions(path: Path = TAKEN_FILE) -> list[dict]:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return []


def _write(rows: list[dict], path: Path = TAKEN_FILE) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    tmp.replace(path)


def listing(signals_path: Path = SIGNALS_FILE, taken_path: Path = TAKEN_FILE,
            requests_path: Path = REQUESTS_FILE) -> dict:
    decided = {d["signal_id"]: d for d in _decisions(taken_path)}
    requested = {r["signal_id"] for r in _decisions(requests_path)}
    rows = sorted(_signals(signals_path), key=lambda s: s.get("date", ""), reverse=True)[:LIST_LIMIT]
    return {"signals": [{**s, "decision": decided.get(s["id"]), "debate_requested": s["id"] in requested} for s in rows],
            "taken": [d for d in decided.values() if d["status"] == "open"]}


def _num(v):
    if v in (None, ""):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        raise SignalError(f"Not a number: {v!r}") from None


def decide(signal_id: str, body: dict, now: float, status: str,
           signals_path: Path = SIGNALS_FILE, taken_path: Path = TAKEN_FILE) -> dict:
    """status: "open" (took it) or "dismissed". Re-deciding replaces the earlier decision."""
    signal = next((s for s in _signals(signals_path) if s["id"] == signal_id), None)
    if not signal:
        raise KeyError(signal_id)
    row = {"signal_id": signal_id, "status": status, "decided_at": now,
           "trader": signal["trader"], "asset": signal.get("asset"), "side": body.get("side") or signal.get("side"),
           "entry": _num(body.get("entry")) if body.get("entry") not in (None, "") else signal.get("entry"),
           "stop": _num(body.get("stop")) if body.get("stop") not in (None, "") else signal.get("stop"),
           "size": _num(body.get("size")), "note": (body.get("note") or "")[:300]}
    rows = [d for d in _decisions(taken_path) if d["signal_id"] != signal_id] + [row]
    _write(rows, taken_path)
    return listing(signals_path, taken_path)


def take(signal_id: str, body: dict) -> dict:
    return decide(signal_id, body, time.time(), "open")


def dismiss(signal_id: str) -> dict:
    return decide(signal_id, {}, time.time(), "dismissed")


def request_debate(signal_id: str, now: float | None = None, signals_path: Path = SIGNALS_FILE,
                   taken_path: Path = TAKEN_FILE, requests_path: Path = REQUESTS_FILE) -> dict:
    """Flag a signal for a council debate. Nothing runs here: Taran asks Claude, who runs it on the Mac."""
    if not any(s["id"] == signal_id for s in _signals(signals_path)):
        raise KeyError(signal_id)
    rows = [r for r in _decisions(requests_path) if r["signal_id"] != signal_id]
    rows.append({"signal_id": signal_id, "requested_at": now or time.time()})
    _write(rows, requests_path)
    return listing(signals_path, taken_path, requests_path)
