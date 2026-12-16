"""Monthly 20% goal on the Yubit account (live-marked). Shared by the API and the daily texts.

Yubit only since 2026-11-04 (Coinbase dropped from the trading floor). Money moved out of Yubit
(roi.transfers_out) still counts as earned; money moved in counts against it.
"""
from . import live


def portfolio(roi: dict) -> dict | None:
    """Yubit month-to-date goal at live prices, falling back to the daily read."""
    if roi.get("month_start") is None:
        return None
    start = roi["month_start"]
    try:
        equity = live.mark(roi)["equity_usd"] if roi.get("balance") is not None else roi.get("equity")
    except Exception:  # noqa: BLE001 - fall back to the daily read if price feeds are down
        equity = roi.get("equity")
    equity = (equity or 0) + (roi.get("transfers_out") or 0)
    target_pct = roi.get("target_pct") or 20
    mtd = (equity / start - 1) * 100
    return {"month_start": round(start, 2), "equity": round(equity, 2), "mtd_pct": round(mtd, 2),
            "target_pct": target_pct, "target_balance": round(start * (1 + target_pct / 100), 2),
            "progress": round(mtd / target_pct, 3), "hit": mtd >= target_pct}
