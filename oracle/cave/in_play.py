""""In the running": every application that got past "applied" (an assessment or interview invite, or an offer),
plus Taran's own read on where each one stands.

Gmail can tell that a company invited him to a round, but not whether he finished it, so the status is his:
  invited  - a round is waiting on him (default for anything Gmail found that isn't rejected)
  waiting  - he did the round and is waiting to hear back
  next     - he got moved on / has the next round lined up
  dead     - closed (rejected, expired, or he passed)
  hidden   - not a real application (gig sites, duplicates of another row)
Gmail rejections close a row on their own unless he has marked it himself.

Stored in data/in_play.json: {"marks": {key: {status, note, updated}}, "manual": [{key, company, round, added}]}.
"""
import json
import os
import re
from datetime import date, datetime

from . import config

STATE_FILE = config.ROOT / "data/in_play.json"
STATUSES = ("invited", "waiting", "next", "dead", "hidden")
ROUND_LABEL = {"assessment": "Assessment", "interview": "Interview", "offer": "Offer"}
MAX_NOTE = 200
MAX_COMPANY = 80


class InPlayError(ValueError):
    pass


def key_of(company: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", company.lower()).strip()


def _load() -> dict:
    try:
        state = json.loads(STATE_FILE.read_text())
    except (OSError, json.JSONDecodeError):
        return {"marks": {}, "manual": []}
    return {"marks": state.get("marks", {}), "manual": state.get("manual", [])}


def _save(state: dict) -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1))
    os.replace(tmp, STATE_FILE)


def _days_since(iso: str | None, today: date) -> int | None:
    return (today - datetime.fromisoformat(iso).date()).days if iso else None


def build(pipeline: list[dict], state: dict | None = None, today: date | None = None) -> list[dict]:
    """pipeline = job.json companies past "submitted" (gmail_jobs.by_company rows)."""
    state = state if state is not None else _load()
    today = today or date.today()
    rows, seen = [], set()
    for c in pipeline:
        key = key_of(c["company"])
        if key in seen:
            continue
        seen.add(key)
        stage = "offer" if c["stage"] == "offer" else c["reached"]
        rows.append({"key": key, "company": c["company"], "round": ROUND_LABEL.get(stage, stage.title()),
                     "gmail_stage": c["stage"], "last": c["last"], "subject": c.get("subject"), "source": "gmail"})
    for m in state["manual"]:
        if m["key"] not in seen:
            seen.add(m["key"])
            rows.append({"key": m["key"], "company": m["company"], "round": m["round"], "gmail_stage": None,
                         "last": m["added"], "subject": None, "source": "manual"})
    for r in rows:
        mark = state["marks"].get(r["key"])
        r["status"] = mark["status"] if mark else ("dead" if r["gmail_stage"] == "rejected" else "invited")
        r["note"] = (mark or {}).get("note", "")
        r["marked"] = mark["updated"] if mark else None
        r["days_quiet"] = _days_since(r["last"], today)
    return sorted(rows, key=lambda r: r["last"] or "", reverse=True)


def set_mark(body: dict, now: datetime) -> dict:
    key = key_of(str(body.get("key") or ""))
    status = body.get("status")
    if not key:
        raise InPlayError("Which company?")
    if status not in STATUSES:
        raise InPlayError(f"Status must be one of {', '.join(STATUSES)}.")
    note = str(body.get("note") or "").strip()[:MAX_NOTE]
    state = _load()
    state["marks"] = {**state["marks"], key: {"status": status, "note": note, "updated": now.isoformat()}}
    _save(state)
    return state


def add_manual(body: dict, now: datetime) -> dict:
    company = re.sub(r"\s+", " ", str(body.get("company") or "")).strip()[:MAX_COMPANY]
    rnd = str(body.get("round") or "").strip()[:40] or "Interview"
    if not key_of(company):
        raise InPlayError("Company name is empty.")
    key = key_of(company)
    state = _load()
    manual = [m for m in state["manual"] if m["key"] != key]
    state["manual"] = [*manual, {"key": key, "company": company, "round": rnd, "added": now.isoformat()}]
    status = body.get("status") if body.get("status") in STATUSES else "waiting"
    state["marks"] = {**state["marks"], key: {"status": status, "note": str(body.get("note") or "").strip()[:MAX_NOTE],
                                              "updated": now.isoformat()}}
    _save(state)
    return state
