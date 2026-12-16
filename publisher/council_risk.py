"""Council tab maths on Taran's live Yubit book: drop scenarios, stops checklist + alert
levels, and which traders' calls his trades followed.

Pure functions over data the publisher already has (latest Yubit snapshot, Watchlist levels,
fund closed trades, graded trader calls). Assumptions are stated where they're made.
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

CFD_CONTRACT = 100                 # 1 CFD lot = 100 shares / 100 oz; SP500 CFD lot = 1 index unit
CFD_CONTRACT_OVERRIDES = {"SP500": 1}
FUTURES_MAINT = 0.005              # ~0.5% of notional maintenance margin (Yubit cross, approx.)
CFD_STOP_OUT = 0.50                # Yubit CFD auto-liquidates under 50% margin level
DROPS = [2, 5, 7.5, 10, 15, 20]    # BTC % drops to stress
CRYPTO_STOCKS = {"COIN", "CRCL", "MSTR", "HOOD"}
COPY_WINDOW = timedelta(hours=24)  # Taran's entry within 24h after a trader's call = "followed"
ALIASES = {"GOLD": "XAU", "XAUUSD": "XAU", "WTI": "CL", "OIL": "CL", "USOIL": "CL", "USO": "CL",
           "SPX": "SP500", "SPX500": "SP500", "ES": "SP500"}


def base(symbol: str) -> str:
    s = symbol.upper().split(".")[0].split(" ")[0]
    for suffix in ("USDT", "USD"):
        if s.endswith(suffix) and len(s) > len(suffix):
            s = s[: -len(suffix)]
    return ALIASES.get(s, s)


def contract(p: dict) -> float:
    if p.get("account") != "cfd":
        return 1.0
    return CFD_CONTRACT_OVERRIDES.get(base(p["symbol"]), CFD_CONTRACT)


def dollars_per_unit(p: dict) -> float:
    """$ P&L per $1 move in the underlying (negative for shorts)."""
    return p["qty"] * contract(p) * (1 if p["side"] == "long" else -1)


def follows_btc(p: dict) -> bool:
    """Assumption for scenarios: crypto and crypto stocks move 1:1 (in %) with BTC; the rest hold."""
    return p.get("asset_class") == "crypto" or base(p["symbol"]) in CRYPTO_STOCKS


def watch_levels(watchlist: dict) -> dict:
    """{base symbol: Watchlist levels} keyed the way Yubit positions are named."""
    out = {}
    for item in (watchlist or {}).get("items", []):
        keys = {base(item.get("ticker", "").replace("-USD", "")), base(item.get("ticker", "").replace("=F", ""))}
        for part in (item.get("yubit") or "").split("/"):
            if part.strip():
                keys.add(base(part.strip()))
        if item.get("ticker") == "CL=F":
            keys.add("CL")
        if item.get("ticker") == "GC=F":
            keys.add("XAU")
        if item.get("ticker") == "^GSPC":
            keys.add("SP500")
        for k in keys - {""}:
            out[k] = {f: item.get(f) for f in ("name", "last", "zone_a", "zone_b", "invalid")}
    return out


def suggested_stop(p: dict, lv: dict | None) -> float | None:
    """Nearest Watchlist level below the mark for a long (Zone A, then B, then invalid)."""
    if not lv or p["side"] != "long":
        return None
    for key in ("zone_a", "zone_b", "invalid"):
        level = lv.get(key)
        if level and level < p["mark"]:
            return level
    return None


def stops(positions: list[dict], levels: dict) -> list[dict]:
    rows = []
    for p in positions:
        per = dollars_per_unit(p)
        lv = levels.get(base(p["symbol"]))
        sugg = None if p.get("sl") else suggested_stop(p, lv)
        level = p.get("sl") or sugg
        rows.append({
            "symbol": p["symbol"], "base": base(p["symbol"]), "side": p["side"], "account": p.get("account"),
            "asset_class": p.get("asset_class"), "mark": p["mark"], "entry": p["entry"],
            "stop": p.get("sl"), "suggested": sugg, "alert_level": level,
            "risk_from_mark": round(per * (level - p["mark"]), 2) if level else None,
            "loss_vs_entry": round(per * (level - p["entry"]), 2) if level else None,
            "zone": lv,
        })
    return rows


def _account(snap: dict, name: str) -> dict:
    return snap.get(name) or {}


def scenarios(snap: dict, levels: dict) -> dict:
    """What a BTC drop of X% does to each account, with every BTC-linked position moving the same %."""
    positions = snap.get("positions") or []
    btc = next((p["mark"] for p in positions if base(p["symbol"]) == "BTC"), None) or (levels.get("BTC") or {}).get("last")
    fut, cfd = _account(snap, "futures"), _account(snap, "cfd")

    def at(drop_pct: float) -> dict:
        f_loss = c_loss = f_notional = 0.0
        for p in positions:
            move = -drop_pct / 100 * p["mark"] if follows_btc(p) else 0.0
            pnl = dollars_per_unit(p) * move
            notional = abs(p["qty"] * contract(p) * (p["mark"] + move))
            if p.get("account") == "cfd":
                c_loss += pnl
            else:
                f_loss += pnl
                f_notional += notional
        f_eq = (fut.get("equity") or 0) + f_loss
        c_eq = (cfd.get("equity") or 0) + c_loss
        return {"drop_pct": drop_pct, "btc": round(btc * (1 - drop_pct / 100), 0) if btc else None,
                "pnl": round(f_loss + c_loss, 2), "futures_equity": round(f_eq, 2), "cfd_equity": round(c_eq, 2),
                "futures_liquidated": f_eq <= f_notional * FUTURES_MAINT,
                "cfd_stopped_out": bool(cfd.get("margin")) and c_eq < CFD_STOP_OUT * cfd["margin"]}

    rows = [at(d) for d in DROPS]
    if btc:
        for key, label in (("zone_a", "Watchlist Zone A"), ("zone_b", "Watchlist Zone B"), ("invalid", "Watchlist invalid")):
            level = (levels.get("BTC") or {}).get(key)
            if level and level < btc:
                rows.append({**at(round((1 - level / btc) * 100, 2)), "label": label})
    rows.sort(key=lambda r: r["drop_pct"])
    liq = next((d / 10 for d in range(1, 1000) if at(d / 10)["futures_liquidated"]), None)
    stop_out = next((d / 10 for d in range(1, 1000) if at(d / 10)["cfd_stopped_out"]), None)
    return {"btc": btc, "rows": rows,
            "futures_liq_drop_pct": liq, "futures_liq_btc": round(btc * (1 - liq / 100)) if btc and liq else None,
            "cfd_stop_out_drop_pct": stop_out, "cfd_stop_out_btc": round(btc * (1 - stop_out / 100)) if btc and stop_out else None,
            "accounts": {"futures_equity": fut.get("equity"), "cfd_equity": cfd.get("equity"), "cfd_margin": cfd.get("margin")}}


def _ts(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None
    except ValueError:
        return None


def copied(closed: list[dict], calls: list[dict]) -> dict:
    """Per trader: Taran's closed trades opened within 24h after that trader called the same asset + side."""
    out: dict = {}
    for t in closed:
        opened = _ts(t.get("opened_at"))
        if not opened:
            continue
        followed = set()
        for c in calls:
            when = _ts(c.get("date"))
            if when and c.get("side") == t["side"] and base(c.get("asset", "")) == base(t["symbol"]) \
                    and when <= opened <= when + COPY_WINDOW:
                followed.add(c["trader"])
        for trader in followed:
            row = out.setdefault(trader, {"trades": 0, "won": 0, "net": 0.0})
            row["trades"] += 1
            row["won"] += t["net_pnl"] > 0
            row["net"] = round(row["net"] + t["net_pnl"], 2)
    return out


def alerts(stop_rows: list[dict]) -> list[dict]:
    """One level per position for the Oracle price watcher to text about."""
    return [{"symbol": r["symbol"], "base": r["base"], "side": r["side"], "account": r["account"],
             "asset_class": r["asset_class"], "level": r["alert_level"], "mark": r["mark"],
             "kind": "stop" if r["stop"] else "suggested stop",
             "risk": r["risk_from_mark"]}
            for r in stop_rows if r["alert_level"]]


def latest_yubit(snap_dir: Path) -> dict:
    files = sorted(p for p in snap_dir.glob("yubit_nav_*.json") if ".am-bak" not in p.name and "bak" not in p.name)
    return json.loads(files[-1].read_text()) if files else {}
