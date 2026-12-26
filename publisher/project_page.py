"""The explainer page for one ML project, from the page.json its folder keeps (personal, so never in git).

Only known fields and chart kinds are published; anything else in the file is dropped.
{"tagline", "updated", "career": str, "what", "why_you", "limits", "next", "need_from_you": [str],
 "findings": [{"head", "body", "confidence": solid|rough|early}], "how": [{"step", "detail"}],
 "charts": [trend | bars | groups], "face": see face_block.py (skin tracker only)}
"""
import json
from pathlib import Path

from publisher.clean import dicts, is_date, num, text
from publisher.face_block import clean_face

CONFIDENCE = ("solid", "rough", "early")
TEXT_LISTS = ("what", "why_you", "limits", "next", "need_from_you")
CHART_TEXT = ("title", "unit", "note", "verdict", "format")


def _value_with_range(raw: dict) -> dict | None:
    """{"value", "lo"?, "hi"?}, or None when the value isn't a usable number."""
    value, lo, hi = (num(raw.get(k)) for k in ("value", "lo", "hi"))
    if value is None:
        return None
    return {"value": value} if lo is None or hi is None else {"value": value, "lo": lo, "hi": hi}


def _trend(raw: dict) -> dict | None:
    points = [{"date": p["date"], **v, **({"approx": True} if p.get("approx") is True else {})}
              for p in dicts(raw.get("points")) if is_date(p.get("date")) and (v := _value_with_range(p))]
    if not points:
        return None
    band = raw.get("band") if isinstance(raw.get("band"), dict) else {}
    lo, hi = num(band.get("lo")), num(band.get("hi"))
    extra = {} if lo is None or hi is None else {"band": {"lo": lo, "hi": hi, "label": text(band.get("label"))}}
    return {"points": sorted(points, key=lambda p: p["date"]), **extra}


def _bars(raw: dict) -> dict | None:
    items = [{"label": text(i.get("label")), **v} for i in dicts(raw.get("items")) if (v := _value_with_range(i))]
    return {"items": items} if items else None


def _groups(raw: dict) -> dict | None:
    groups = [text(g) for g in raw.get("groups") or []]
    series = [{"label": text(s.get("label")), "values": s["values"]} for s in dicts(raw.get("series"))
              if isinstance(s.get("values"), list) and len(s["values"]) == len(groups)
              and all(num(v) is not None for v in s["values"])]
    return {"groups": groups, "series": series} if groups and series else None


CHARTS = {"trend": _trend, "bars": _bars, "groups": _groups}


def _chart(raw: dict) -> dict | None:
    kind = raw.get("kind")
    body = CHARTS[kind](raw) if kind in CHARTS else None
    return body and {"kind": kind, **{k: text(raw.get(k)) for k in CHART_TEXT if text(raw.get(k))}, **body}


def clean_page(raw) -> dict | None:
    """Keep only what the site shows, or None when there is no usable page."""
    if not isinstance(raw, dict):
        return None
    findings = [{"head": text(f.get("head")), "body": text(f.get("body")),
                 "confidence": f.get("confidence") if f.get("confidence") in CONFIDENCE else "rough"}
                for f in dicts(raw.get("findings")) if text(f.get("head"))]
    return {
        **{k: text(raw.get(k)) for k in ("tagline", "updated", "career")},
        **{k: [text(t) for t in raw.get(k) or [] if text(t)] if isinstance(raw.get(k), list) else [] for k in TEXT_LISTS},
        "findings": findings,
        "how": [{"step": text(s.get("step")), "detail": text(s.get("detail"))} for s in dicts(raw.get("how"))],
        "charts": [c for c in map(_chart, dicts(raw.get("charts"))) if c],
        "face": clean_face(raw.get("face")),
    }


def load_page(folder: Path) -> dict | None:
    """A missing or broken page.json means no page; the progress card still works."""
    try:
        return clean_page(json.loads((folder / "page.json").read_text()))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        print(f"ml_projects: {folder.name}/page.json unreadable: {exc}")
        return None
