"""Market data from Alpaca (daily bars).

Needs ALPACA_API_KEY_ID and ALPACA_API_SECRET_KEY in the environment.
The feed is set by ALPACA_DATA_FEED. Default "sip": consolidated volume and
history back to 2016, free for bars older than 15 minutes (we always ask for
data ending 20 minutes ago). "iex" only starts in late 2018 and its volume is
a small slice of the market, which breaks the $50m/day liquidity filter.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent


class MissingCredentials(RuntimeError):
    pass


def _keys() -> tuple[str, str]:
    key = os.environ.get("ALPACA_API_KEY_ID")
    secret = os.environ.get("ALPACA_API_SECRET_KEY")
    if not key or not secret:
        raise MissingCredentials(
            "ALPACA_API_KEY_ID and ALPACA_API_SECRET_KEY must be set in the environment"
        )
    return key, secret


def load_universe(path: Path = ROOT / "config" / "universe.txt") -> list[str]:
    symbols = []
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip().upper()
        symbols.extend(line.split())
    return sorted(set(symbols))


def fetch_daily_bars(symbols: list[str], start: datetime, end: datetime | None = None) -> dict[str, pd.DataFrame]:
    from alpaca.data.historical import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame
    from alpaca.data.enums import Adjustment, DataFeed

    key, secret = _keys()
    feed = DataFeed(os.environ.get("ALPACA_DATA_FEED", "sip"))
    client = StockHistoricalDataClient(key, secret)
    end = end or datetime.now(timezone.utc) - timedelta(minutes=20)
    out: dict[str, pd.DataFrame] = {}
    for i in range(0, len(symbols), 50):
        chunk = symbols[i : i + 50]
        req = StockBarsRequest(
            symbol_or_symbols=chunk, timeframe=TimeFrame.Day, start=start, end=end,
            adjustment=Adjustment.ALL, feed=feed,
        )
        df = client.get_stock_bars(req).df
        if df.empty:
            continue
        for sym, g in df.groupby(level="symbol"):
            g = g.droplevel("symbol")
            g.index = pd.to_datetime(g.index).tz_convert("America/New_York").normalize().tz_localize(None)
            out[sym] = g[["open", "high", "low", "close", "volume"]].sort_index()
    return out


def cache_bars(bars: dict[str, pd.DataFrame], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for sym, df in bars.items():
        df.to_csv(folder / f"{sym}.csv")


def load_cached_bars(folder: Path) -> dict[str, pd.DataFrame]:
    out = {}
    for f in sorted(folder.glob("*.csv")):
        df = pd.read_csv(f, index_col=0, parse_dates=True)
        out[f.stem] = df.sort_index()
    return out
