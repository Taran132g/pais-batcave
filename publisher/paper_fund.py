"""Paper fund section of the snapshot (trade.getpais.company Fund tab).

Source: ~/trading-council (the Trading Council v2 project). Its dashboard.py marks the paperMoney fund to the
latest prices and writes state/dashboard.json; this module reruns it when the file is stale and ships it.
"""
import json
import math
import subprocess
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TC_DIR = Path.home() / "trading-council"
DASHBOARD = TC_DIR / "state/dashboard.json"
PYTHON = TC_DIR / ".venv/bin/python"
MARKET_STALE_S = 10 * 60      # refresh every 10 min while US markets are open
CLOSED_STALE_S = 6 * 60 * 60  # otherwise a few times a day (catches the close and holdings edits)
TIMEOUT_S = 120
ET = ZoneInfo("America/New_York")


def _market_open(now: datetime) -> bool:
    t = now.astimezone(ET)
    return t.weekday() < 5 and (9, 30) <= (t.hour, t.minute) <= (16, 30)


def _stale(now: datetime) -> bool:
    if not DASHBOARD.exists():
        return True
    age = time.time() - DASHBOARD.stat().st_mtime
    inputs = [TC_DIR / "config/holdings.json", TC_DIR / "config/journal.csv", TC_DIR / "state/candidates.json"]
    edited = any(p.exists() and p.stat().st_mtime > DASHBOARD.stat().st_mtime for p in inputs)
    return edited or age > (MARKET_STALE_S if _market_open(now) else CLOSED_STALE_S)


def _clean(o):
    """NaN/inf are not valid JSON for the browser: turn them into null."""
    if isinstance(o, float):
        return None if math.isnan(o) or math.isinf(o) else o
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    return o


ORACLE = "ubuntu@129.159.182.210"
ORACLE_KEY = Path.home() / ".ssh/oracle_pais.key"
SSH = f"ssh -i {ORACLE_KEY} -o BatchMode=yes -o ConnectTimeout=15"
RSYNC_EXCLUDES = [".venv", "cache", "logs", "reports", "research/universe", "research/ohlc.pkl", ".git", "__pycache__",
                  "state/daily_closes.jsonl"]   # the Oracle box owns the close log (it runs daily.py)


def sync_oracle() -> None:
    """The weekday close report runs on Oracle (trading-council-daily.timer) so it fires with the Mac asleep.
    Push code + config + this week's candidates there; pull the close log back for the dashboard."""
    excl = [a for e in RSYNC_EXCLUDES for a in ("--exclude", e)]
    subprocess.run(["rsync", "-az", "-e", SSH, *excl, f"{TC_DIR}/", f"{ORACLE}:trading-council/"],
                   capture_output=True, timeout=60, check=True)
    subprocess.run(["rsync", "-az", "-e", SSH, f"{ORACLE}:trading-council/state/daily_closes.jsonl",
                    str(TC_DIR / "state/daily_closes.jsonl")], capture_output=True, timeout=60, check=True)


def build() -> dict:
    if not TC_DIR.exists():
        return {"status": "error", "error": "~/trading-council not found"}
    try:
        sync_oracle()
    except (subprocess.SubprocessError, OSError) as exc:
        print(f"[paper_fund] oracle sync failed: {exc}")
    if _stale(datetime.now(ET)):
        res = subprocess.run([str(PYTHON), "dashboard.py"], cwd=TC_DIR, capture_output=True, text=True, timeout=TIMEOUT_S)
        if res.returncode != 0 and not DASHBOARD.exists():
            return {"status": "error", "error": (res.stderr or res.stdout)[-300:]}
    snap = _clean(json.loads(DASHBOARD.read_text()))
    snap["age_s"] = int(time.time() - DASHBOARD.stat().st_mtime)
    return snap
