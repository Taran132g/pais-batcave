"""Position alerts (runs on Oracle every 2 min via pais-cave-alerts.timer).

Reads the alert levels the Mac publishes in snapshot.council.alerts (one per open Yubit
position: its stop, or the suggested Watchlist stop when none is set), prices each with the
same feeds the live desk uses, and sends ONE Telegram message when a level is crossed.
A level re-arms once price recovers 1% back past it, so a chop around the line doesn't spam.

Telegram creds: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID in ~/pais-cave/.env.
"""
import asyncio
import json
import logging
import os
from pathlib import Path

import httpx

from . import market_prices, yubit_mark

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "data/snapshot.json"
STATE = ROOT / "data/position_alerts_state.json"
REARM = 0.01

log = logging.getLogger("position_alerts")


def _env() -> dict:
    env = dict(os.environ)
    try:
        for line in (ROOT / ".env").read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip().strip('"'))
    except OSError:
        pass
    return env


def crossed(alert: dict, price: float) -> bool:
    return price <= alert["level"] if alert["side"] == "long" else price >= alert["level"]


def rearmed(alert: dict, price: float) -> bool:
    lvl = alert["level"]
    return price > lvl * (1 + REARM) if alert["side"] == "long" else price < lvl * (1 - REARM)


def key(alert: dict) -> str:
    return f"{alert['symbol']}@{alert['level']}"


def message(alert: dict, price: float) -> str:
    sym = alert["symbol"].removesuffix("USDT").removesuffix(".s")
    what = "your stop" if alert["kind"] == "stop" else "the suggested stop (NO stop set on Yubit)"
    act = "Check it filled." if alert["kind"] == "stop" else "Decide now: close, cut size, or set a stop."
    return (f"🚨 {sym} {alert['side']} hit {what} at {alert['level']:,}\n"
            f"Price now {price:,.4g}. {act}\n"
            f"(Planned loss at this level: ${alert.get('risk') or 0:,.0f} vs the last Yubit read.)")


def plan(alerts: list[dict], prices: dict, fired: set) -> tuple[list[tuple[dict, float]], set]:
    """Which alerts to send now, and the new fired set. Pure, for tests."""
    send, still = [], set()
    for a in alerts:
        price = prices.get(a["symbol"])
        k = key(a)
        if price is None:
            if k in fired:
                still.add(k)
            continue
        if crossed(a, price):
            if k not in fired:
                send.append((a, price))
            still.add(k)
        elif k in fired and not rearmed(a, price):
            still.add(k)
    return send, still


async def _prices(alerts: list[dict]) -> dict:
    out = {}
    for a in alerts:
        for ticker, cls in yubit_mark.price_keys({"symbol": a["symbol"], "account": a.get("account"),
                                                  "asset_class": a.get("asset_class")}):
            price = await market_prices.get_price(ticker, cls)
            ref = a.get("mark")
            if price and (not ref or abs(price / ref - 1) < 0.30):   # guard against a wrong-ticker match
                out[a["symbol"]] = price
                break
    return out


def run() -> int:
    try:
        alerts = json.loads(SNAPSHOT.read_text()).get("council", {}).get("alerts") or []
    except (OSError, json.JSONDecodeError) as exc:
        log.error("no snapshot: %s", exc)
        return 1
    try:
        fired = set(json.loads(STATE.read_text()))
    except (OSError, json.JSONDecodeError):
        fired = set()
    prices = asyncio.run(_prices(alerts))
    send, fired = plan(alerts, prices, fired)
    env = _env()
    token, chat = env.get("TELEGRAM_BOT_TOKEN"), env.get("TELEGRAM_CHAT_ID")
    for alert, price in send:
        if not (token and chat):
            log.error("Telegram creds missing; would send: %s", message(alert, price))
            continue
        try:
            httpx.post(f"https://api.telegram.org/bot{token}/sendMessage",
                       data={"chat_id": chat, "text": message(alert, price)}, timeout=20).raise_for_status()
            log.info("sent %s at %s", key(alert), price)
        except httpx.HTTPError as exc:
            log.error("telegram failed for %s: %s", key(alert), exc)
            fired.discard(key(alert))   # retry next run
    STATE.write_text(json.dumps(sorted(fired)))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    raise SystemExit(run())
