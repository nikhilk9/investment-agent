"""Broker: the ONLY module that talks to Alpaca's trading API.

Modes (env AGENT_MODE):
  dry_run  (default) never sends an order; logs what it would do
  paper    Alpaca paper account
  live     real money; refused unless AGENT_LIVE_CONFIRMED=yes is also set

Every order passes risk.evaluate() and a fresh price-drift check first.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

from .config import Config
from .data import _keys
from .models import AccountState, Decision, Position


class LiveTradingNotConfirmed(RuntimeError):
    pass


def mode() -> str:
    m = os.environ.get("AGENT_MODE", "dry_run")
    if m not in ("dry_run", "paper", "live"):
        raise ValueError(f"AGENT_MODE must be dry_run, paper or live, not {m!r}")
    if m == "live" and os.environ.get("AGENT_LIVE_CONFIRMED") != "yes":
        raise LiveTradingNotConfirmed("live mode needs AGENT_LIVE_CONFIRMED=yes")
    return m


@dataclass
class OrderResult:
    symbol: str
    side: str
    status: str
    notional: Optional[float] = None
    qty: Optional[float] = None
    broker_order_id: Optional[str] = None
    reason: str = ""


class Broker:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.mode = mode()
        self._client = None
        if self.mode != "dry_run":
            from alpaca.trading.client import TradingClient

            key, secret = _keys()
            self._client = TradingClient(key, secret, paper=(self.mode == "paper"))

    # ---- account -------------------------------------------------------
    def account_state(self, peak_equity: float, start_of_day_equity: float,
                      stops: dict[str, float], buys_today: int) -> AccountState:
        if self._client is None:
            raise RuntimeError("account_state needs paper or live mode")
        acct = self._client.get_account()
        if acct.trading_blocked or acct.account_blocked:
            raise RuntimeError("Alpaca reports the account is blocked")
        positions = []
        for p in self._client.get_all_positions():
            positions.append(Position(
                symbol=p.symbol, qty=float(p.qty), entry_price=float(p.avg_entry_price),
                stop=stops.get(p.symbol, 0.0),
            ))
        equity = float(acct.equity)
        # Settled cash: Alpaca exposes non-marginable buying power for cash accounts.
        settled = float(getattr(acct, "non_marginable_buying_power", acct.cash))
        return AccountState(
            equity=equity, settled_cash=settled,
            peak_equity=max(peak_equity, equity),
            start_of_day_equity=start_of_day_equity,
            positions=positions, buys_today=buys_today,
        )

    def latest_price(self, symbol: str) -> float:
        from alpaca.data.historical import StockHistoricalDataClient
        from alpaca.data.requests import StockLatestTradeRequest

        key, secret = _keys()
        client = StockHistoricalDataClient(key, secret)
        trade = client.get_stock_latest_trade(StockLatestTradeRequest(symbol_or_symbols=symbol))
        return float(trade[symbol].price)

    # ---- orders --------------------------------------------------------
    def buy(self, decision: Decision, current_price: float) -> OrderResult:
        plan = decision.plan
        if not decision.approved:
            return OrderResult(plan.symbol, "buy", "refused", reason="risk manager did not approve")
        drift = abs(current_price - plan.entry_mid) / plan.entry_mid * 100
        if drift > self.cfg.limit("execution.max_price_drift_pct"):
            return OrderResult(plan.symbol, "buy", "cancelled",
                               reason=f"price moved {drift:.1f}% from the plan")
        if not (plan.stop < current_price <= plan.entry_high):
            return OrderResult(plan.symbol, "buy", "cancelled",
                               reason=f"price {current_price:.2f} outside entry zone")
        if self.mode == "dry_run":
            return OrderResult(plan.symbol, "buy", "dry_run", notional=decision.notional)

        from alpaca.trading.enums import OrderSide, TimeInForce
        from alpaca.trading.requests import MarketOrderRequest

        order = self._client.submit_order(MarketOrderRequest(
            symbol=plan.symbol, notional=round(decision.notional, 2),
            side=OrderSide.BUY, time_in_force=TimeInForce.DAY,
        ))
        return OrderResult(plan.symbol, "buy", str(order.status), notional=decision.notional,
                           broker_order_id=str(order.id))

    def sell_all(self, symbol: str, reason: str) -> OrderResult:
        if self.mode == "dry_run":
            return OrderResult(symbol, "sell", "dry_run", reason=reason)
        order = self._client.close_position(symbol)
        return OrderResult(symbol, "sell", str(order.status), broker_order_id=str(order.id), reason=reason)

    def sell_fraction(self, symbol: str, fraction: float, reason: str) -> OrderResult:
        if not 0 < fraction <= 1:
            raise ValueError("fraction must be in (0, 1]")
        if self.mode == "dry_run":
            return OrderResult(symbol, "sell", "dry_run", reason=reason)
        from alpaca.trading.requests import ClosePositionRequest

        order = self._client.close_position(
            symbol, close_options=ClosePositionRequest(percentage=str(round(fraction * 100, 2)))
        )
        return OrderResult(symbol, "sell", str(order.status), broker_order_id=str(order.id), reason=reason)

    def kill_switch(self) -> str:
        """Cancel every open order. Positions are left as they are."""
        if self.mode == "dry_run":
            return "dry_run: nothing to cancel"
        self._client.cancel_orders()
        return "all open orders cancelled"


# ---- agent-tagged orders (see agent/book.py) --------------------------------
class AgentOrders:
    """Order calls that carry the agent's tag. Paper or live only."""

    def __init__(self, broker: Broker):
        if broker.mode == "dry_run":
            raise RuntimeError("agent orders need AGENT_MODE=paper (or live)")
        self.b = broker
        self.c = broker._client

    def facts(self, since: str = "2026-12-01"):
        from datetime import datetime, timezone

        from alpaca.trading.enums import QueryOrderStatus
        from alpaca.trading.requests import GetOrdersRequest

        from .book import OrderFact, parse_tag

        out, until = [], None
        after = datetime.fromisoformat(since).replace(tzinfo=timezone.utc)
        while True:
            batch = self.c.get_orders(GetOrdersRequest(
                status=QueryOrderStatus.ALL, limit=500, after=after, until=until, direction="desc"))
            for o in batch:
                if parse_tag(o.client_order_id):
                    out.append(OrderFact(
                        client_order_id=o.client_order_id, side=o.side.value, status=o.status.value,
                        filled_qty=float(o.filled_qty or 0),
                        filled_avg_price=float(o.filled_avg_price) if o.filled_avg_price else None,
                        submitted_at=o.submitted_at.isoformat()))
            if len(batch) < 500:
                return out
            until = batch[-1].submitted_at

    def open_orders(self, symbol: Optional[str] = None):
        from alpaca.trading.enums import QueryOrderStatus
        from alpaca.trading.requests import GetOrdersRequest

        from .book import parse_tag

        req = GetOrdersRequest(status=QueryOrderStatus.OPEN, symbols=[symbol] if symbol else None)
        return [o for o in self.c.get_orders(req) if parse_tag(o.client_order_id)]

    def cancel(self, kinds=("stop",), symbol: Optional[str] = None) -> int:
        from .book import parse_tag

        n = 0
        for o in self.open_orders(symbol):
            if parse_tag(o.client_order_id).kind in kinds:
                self.c.cancel_order_by_id(o.id)
                n += 1
        return n

    def limit_buy(self, symbol: str, qty: float, limit: float, tag: str):
        from alpaca.trading.enums import OrderSide, TimeInForce
        from alpaca.trading.requests import LimitOrderRequest

        return self.c.submit_order(LimitOrderRequest(
            symbol=symbol, qty=round(qty, 6), limit_price=round(limit, 2), side=OrderSide.BUY,
            time_in_force=TimeInForce.DAY, client_order_id=tag))

    def stop_sell(self, symbol: str, qty: float, stop: float, tag: str):
        from alpaca.trading.enums import OrderSide, TimeInForce
        from alpaca.trading.requests import StopOrderRequest

        return self.c.submit_order(StopOrderRequest(
            symbol=symbol, qty=round(qty, 6), stop_price=round(stop, 2), side=OrderSide.SELL,
            time_in_force=TimeInForce.DAY, client_order_id=tag))

    def market_sell(self, symbol: str, qty: float, tag: str):
        from alpaca.trading.enums import OrderSide, TimeInForce
        from alpaca.trading.requests import MarketOrderRequest

        return self.c.submit_order(MarketOrderRequest(
            symbol=symbol, qty=round(qty, 6), side=OrderSide.SELL,
            time_in_force=TimeInForce.DAY, client_order_id=tag))

    def outside_positions(self) -> set[str]:
        """Symbols the account holds that the agent did not buy (left alone)."""
        return {p.symbol for p in self.c.get_all_positions()}
