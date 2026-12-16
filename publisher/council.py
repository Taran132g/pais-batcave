"""Trader Council tab: the six Telegram traders Taran follows, from ~/agentic_os/trader_watch.

Sections: leaderboard (traders + Taran's own row graded in R + what following each trader earned him),
weight network, positions vs council, risk scenarios, stops + alert levels, council debates
(run only when Taran asks Claude) + their backtest, and the latest 8:00 brief. Signals come live from Oracle.
The trade journal reuses the fund section. The brief and feed stay in Telegram.
  council.json      graded ranking + weights (absent until the first council run finishes)
  graded.jsonl      every extracted call with its real-price outcome → recent stance per market
  traders.json      roster + trust priors (fallback weights before the ranking exists)
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from server import config

from . import council_risk as risk

WATCH_DIR = config.HOME / "agentic_os/data/trader_watch"
ROSTER_FILE = config.HOME / "agentic_os/trader_watch/traders.json"
WATCHLIST_FILE = config.ROOT / "data/watchlist.json"
DEBATES_SHOWN = 12
HEADLINES_SHOWN = 6
STANCE_DAYS = 10          # a trader's view on a market = their calls from the last 10 days
MARKETS = ["BTC", "ETH", "Alts", "Gold", "Oil", "Indices", "Stocks"]
ALIASES = {"XAU": "Gold", "GOLD": "Gold", "XAG": "Gold", "SILVER": "Gold", "WTI": "Oil", "OIL": "Oil",
           "CL": "Oil", "USOIL": "Oil", "BRENT": "Oil", "SPX": "Indices", "SP500": "Indices", "SPX500": "Indices",
           "NDX": "Indices", "NAS100": "Indices", "NASDAQ": "Indices", "DJ30": "Indices", "DXY": "Indices",
           "NI225": "Indices", "GER30": "Indices", "UK100": "Indices"}
STOCKS = {"NVDA", "COIN", "CRCL", "MSTR", "TSLA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "PLTR", "HOOD",
          "AMD", "COHR", "CRDO", "MRNA", "SNDK", "ORCL", "AVGO", "TSM", "NFLX", "SHOP", "IBM", "SPCX", "PYPL"}


def market_of(symbol: str) -> str:
    """BTCUSDT / XAUUSD.s / SP500 / COHR -> one of MARKETS."""
    s = symbol.upper().split(".")[0]
    for suffix in ("USDT", "USD"):
        if s.endswith(suffix) and len(s) > len(suffix):
            s = s[: -len(suffix)]
    if s in ("BTC", "ETH"):
        return s
    if s in ALIASES:
        return ALIASES[s]
    return "Stocks" if s in STOCKS else "Alts"


def stances(calls: list[dict], now: datetime, days: int = STANCE_DAYS) -> dict:
    """{market: {trader: -1..+1}} from each trader's recent calls (long +, short -, by confidence)."""
    cutoff = now - timedelta(days=days)
    acc: dict = {}
    for c in calls:
        try:
            when = datetime.fromisoformat(c["date"])
        except (KeyError, ValueError):
            continue
        if when < cutoff or c.get("side") not in ("long", "short"):
            continue
        sign = 1 if c["side"] == "long" else -1
        acc.setdefault(market_of(c.get("asset", "")), {}).setdefault(c["trader"], []).append(sign * (c.get("confidence") or 0.7))
    return {m: {t: round(max(-1.0, min(1.0, sum(v) / len(v))), 2) for t, v in by.items()} for m, by in acc.items()}


def _jsonl(path: Path) -> list[dict]:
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


def _book(calls: list[dict], closed: list[dict], yubit: dict, watchlist: dict) -> dict:
    levels = risk.watch_levels(watchlist)
    stop_rows = risk.stops(yubit.get("positions") or [], levels)
    return {"copied": risk.copied(closed, calls), "stops": stop_rows,
            "alerts": risk.alerts(stop_rows), "scenarios": risk.scenarios(yubit, levels),
            "yubit_as_of": yubit.get("as_of")}


def _debates(watch_dir: Path, n: int = DEBATES_SHOWN) -> list[dict]:
    """Newest council debates (run by Claude on request), trimmed for the page."""
    out = []
    for path in sorted((watch_dir / "debates").glob("*.json"), reverse=True)[:n]:
        d = _load(path)
        if not d:
            continue
        news = d.get("news") or {}
        out.append({**{k: d.get(k) for k in ("id", "created", "asset", "side", "question", "signal_id", "consensus",
                                                 "agreement", "verdict", "position")},
                    "voices": sorted(d.get("voices") or [], key=lambda v: -(v.get("weight") or 0)),
                    "news": {"levels": news.get("levels"), "structure": news.get("structure"),
                             "headlines": (news.get("headlines") or [])[:HEADLINES_SHOWN]}})
    return out


def _brief(watch_dir: Path) -> dict | None:
    """Latest 8:00 trader brief (also sent to Telegram)."""
    state = _load(watch_dir / "brief_state.json") or {}
    if not state.get("last_brief_text"):
        return None
    return {"at": state.get("last_brief"), "text": state["last_brief_text"], "posts": state.get("last_brief_posts")}


def _backtest(watch_dir: Path) -> dict | None:
    bt = _load(watch_dir / "debate_backtest.json")
    return {k: v for k, v in bt.items() if k != "rows"} if bt else None


def _load(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _fallback_ranking(roster: list[dict]) -> list[dict]:
    total = sum(t.get("weight", 1) for t in roster) or 1
    return [{"name": t["name"], "weight": round(t.get("weight", 1) / total, 3), "prior": t.get("weight", 1)}
            for t in sorted(roster, key=lambda t: t.get("weight", 1), reverse=True)]


def build(watch_dir: Path = WATCH_DIR, roster_file: Path = ROSTER_FILE, now: datetime | None = None,
          closed: list[dict] | None = None, yubit: dict | None = None, watchlist: dict | None = None) -> dict:
    """closed = fund closed trades since inception; yubit = latest Yubit snapshot (defaults read from disk)."""
    roster = _load(roster_file) or []
    if not roster:
        return {"status": "none"}
    council = _load(watch_dir / "council.json")
    calls = _jsonl(watch_dir / "graded.jsonl")
    return {
        "status": "ok",
        "ranked": bool(council),
        "ranking_at": council.get("generated_at") if council else None,
        "ranking": council["traders"] if council else _fallback_ranking(roster),
        "markets": MARKETS,
        "stances": stances(calls, now or datetime.now(timezone.utc)),
        "me": council.get("me") if council else None,   # Taran graded in R like the traders
        "debates": _debates(watch_dir),
        "brief": _brief(watch_dir),
        "debate_backtest": _backtest(watch_dir),
        **_book(calls, closed if closed is not None else _fund_closed(),
                yubit if yubit is not None else risk.latest_yubit(config.YUBIT_SNAPSHOTS),
                watchlist if watchlist is not None else (_load(WATCHLIST_FILE) or {})),
    }


def _fund_closed() -> list[dict]:
    from . import fund
    fl = fund.ledger()
    return fl.closed_trades(since=fl.inception_ts())
