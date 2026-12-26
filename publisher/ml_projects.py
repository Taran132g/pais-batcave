"""ML projects on the CAREER tab: how far each personal ML project is, from the progress.json each project keeps.

Each project folder (listed in data/ml_projects.json) holds a progress.json that its own Claude Code session updates:
{"id", "title", "folder", "status": active|planned|paused|done, "started", "updated", "note",
 "milestones": [{"name", "due", "tasks": [{"id", "t", "pct": 0-100}]}]}
Percentages are computed here, so the projects only record task progress.
An optional page.json next to it is the project's explainer page (project_page.py).
"""
import json
from datetime import date, datetime
from pathlib import Path

from publisher.project_page import load_page

STATUSES = ("active", "planned", "paused", "done")


def _pct(tasks: list) -> int:
    if not tasks:
        return 0
    return round(sum(min(max(float(t.get("pct", 0)), 0), 100) for t in tasks) / len(tasks))


def _days_since(stamp: str, today: date) -> int | None:
    try:
        return (today - datetime.fromisoformat(stamp).date()).days
    except (TypeError, ValueError):
        return None


def summarize(doc: dict, today: date) -> dict:
    """One project's progress.json → what the site shows."""
    milestones = []
    for m in doc.get("milestones") or []:
        tasks = [{"id": t.get("id", ""), "t": t.get("t", ""), "pct": round(min(max(float(t.get("pct", 0)), 0), 100))}
                 for t in m.get("tasks") or []]
        milestones.append({"name": m.get("name", "Milestone"), "due": m.get("due"), "pct": _pct(tasks), "tasks": tasks})
    current = next((i for i, m in enumerate(milestones) if m["pct"] < 100), len(milestones) - 1)
    all_tasks = [t for m in milestones for t in m["tasks"]]
    status = doc.get("status") if doc.get("status") in STATUSES else "active"
    return {
        "id": doc.get("id", ""),
        "title": doc.get("title", doc.get("id", "")),
        "folder": doc.get("folder", ""),
        "status": status,
        "started": doc.get("started"),
        "note": doc.get("note", ""),
        "updated": doc.get("updated"),
        "days_since_update": _days_since(doc.get("updated"), today),
        "pct": _pct(all_tasks),
        "milestone_index": max(current, 0),
        "milestones": milestones,
    }


def build(folders: list[str], today: date | None = None) -> dict:
    """Read every project's progress.json. Missing or broken files show up as such instead of failing the tab."""
    today = today or date.today()
    projects = []
    for folder in folders:
        path = Path(folder).expanduser() / "progress.json"
        try:
            projects.append({**summarize(json.loads(path.read_text()), today), "page": load_page(path.parent)})
        except FileNotFoundError:
            projects.append({"id": Path(folder).name, "title": Path(folder).name, "folder": folder, "status": "missing"})
        except (json.JSONDecodeError, ValueError, TypeError, AttributeError):
            projects.append({"id": Path(folder).name, "title": Path(folder).name, "folder": folder, "status": "unreadable"})
    active = [p for p in projects if p["status"] == "active"]
    return {
        "status": "ok",
        "projects": projects,
        "active_avg_pct": round(sum(p["pct"] for p in active) / len(active)) if active else 0,
    }


def build_from_config(config_file: Path) -> dict:
    if not config_file.exists():
        return {"status": "none"}
    cfg = json.loads(config_file.read_text())
    out = build(cfg.get("folders", []))
    out["checkpoint"] = cfg.get("checkpoint")
    return out
