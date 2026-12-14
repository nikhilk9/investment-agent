"""Glue for the paper/live pilot: where state lives, and the agent's account.

State (plans, journal) lives in AGENT_STATE_DIR so it survives container
restarts; point it at the project's shared folder when running scheduled.
The money side never depends on that folder: it is rebuilt from Alpaca.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .book import Book, build_book
from .config import Config
from .models import AccountState, Position

ROOT = Path(__file__).resolve().parent.parent


def state_dir() -> Path:
    d = Path(os.environ.get("AGENT_STATE_DIR", ROOT / "data"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def today_utc() -> date:
    return datetime.now(timezone.utc).date()


def previous_weekday(d: date) -> date:
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def load_book(agent_orders, cfg: Config) -> Book:
    return build_book(agent_orders.facts(), cfg.limit("account.pilot_capital"))


def latest_prices(symbols) -> dict[str, float]:
    if not symbols:
        return {}
    from alpaca.data.historical import StockHistoricalDataClient
    from alpaca.data.requests import StockLatestTradeRequest

    from .data import _keys

    key, secret = _keys()
    trades = StockHistoricalDataClient(key, secret).get_stock_latest_trade(
        StockLatestTradeRequest(symbol_or_symbols=list(symbols)))
    return {s: float(t.price) for s, t in trades.items()}


def account_state(book: Book, prices: dict[str, float], journal, buys_today: int) -> AccountState:
    equity = book.equity(prices)
    peak, sod = journal.peak_and_last_equity(default=equity)
    settled = book.cash - book.unsettled(previous_weekday(today_utc()))
    return AccountState(
        equity=equity, settled_cash=max(0.0, settled),
        peak_equity=max(peak, equity), start_of_day_equity=sod,
        positions=[Position(s, p.qty, p.entry_price, p.stop, p.target, p.opened)
                   for s, p in book.positions.items()],
        buys_today=buys_today,
    )
