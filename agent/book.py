"""The agent's own book, rebuilt from its Alpaca orders.

The paper account holds more than the pilot (Alpaca gives $100k of fake
money, and it may hold positions the agent did not open). The agent only
counts orders it tagged itself, so its book is:

    cash      = pilot_capital - money spent on agent buys + money from agent sells
    positions = agent-bought shares minus agent-sold shares, per symbol

Every agent order carries a client_order_id of the form

    ia:<kind>:<plan_id>:<symbol>:<stop>:<target>:<yyyymmdd>:<nonce>

kind is buy | stop | tp (take-profit part sale) | exit (full exit).
Stop and target travel with the orders, so nothing is lost when the
container is replaced: Alpaca is the record.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable, Optional

PREFIX = "ia"
KINDS = ("buy", "stop", "tp", "exit")


def make_tag(kind: str, plan_id: int, symbol: str, stop: float, target: float, day: date) -> str:
    if kind not in KINDS:
        raise ValueError(f"unknown order kind {kind!r}")
    return f"{PREFIX}:{kind}:{plan_id}:{symbol}:{stop:.4f}:{target:.4f}:{day:%Y%m%d}:{secrets.token_hex(3)}"


@dataclass
class Tag:
    kind: str
    plan_id: int
    symbol: str
    stop: float
    target: float
    day: date


def parse_tag(client_order_id: Optional[str]) -> Optional[Tag]:
    if not client_order_id or not client_order_id.startswith(PREFIX + ":"):
        return None
    parts = client_order_id.split(":")
    if len(parts) != 8 or parts[1] not in KINDS:
        return None
    d = parts[6]
    return Tag(parts[1], int(parts[2]), parts[3], float(parts[4]), float(parts[5]),
               date(int(d[:4]), int(d[4:6]), int(d[6:])))


@dataclass
class OrderFact:
    """The parts of an Alpaca order the book needs (keeps tests broker-free)."""
    client_order_id: str
    side: str                     # buy | sell
    status: str
    filled_qty: float
    filled_avg_price: Optional[float]
    submitted_at: str             # ISO time, used for ordering


@dataclass
class BookPosition:
    symbol: str
    qty: float
    cost: float                   # dollars paid for the shares still held
    stop: float
    target: float
    plan_id: int
    opened: date
    partial_done: bool = False
    bought_qty: float = 0.0       # totals over the position's life, for the closed-trade record
    bought_cost: float = 0.0
    sold_qty: float = 0.0
    proceeds: float = 0.0
    pnl: float = 0.0

    @property
    def entry_price(self) -> float:
        return self.cost / self.qty if self.qty > 0 else 0.0


@dataclass(frozen=True)
class ClosedPosition:
    symbol: str
    plan_id: int
    opened: date
    closed: date
    entry_price: float            # average buy price
    exit_price: float             # average sell price
    qty: float                    # shares bought over the position's life
    pnl: float


@dataclass
class Book:
    cash: float
    positions: dict[str, BookPosition] = field(default_factory=dict)
    realized_pnl: float = 0.0
    sells: list = field(default_factory=list)      # (fill date, proceeds), for settlement
    closed: list = field(default_factory=list)     # ClosedPosition, one per fully exited position

    def unsettled(self, since: date) -> float:
        """Sale proceeds from `since` onward (US stocks settle T+1)."""
        return sum(v for d, v in self.sells if d >= since)

    def equity(self, prices: dict[str, float]) -> float:
        return self.cash + sum(p.qty * prices.get(s, p.entry_price) for s, p in self.positions.items())


def build_book(orders: Iterable[OrderFact], pilot_capital: float) -> Book:
    book = Book(cash=pilot_capital)
    for o in sorted(orders, key=lambda o: o.submitted_at):
        tag = parse_tag(o.client_order_id)
        if tag is None:
            continue
        # Stop levels move with each day's stop order, filled or not.
        pos = book.positions.get(tag.symbol)
        if pos is not None and tag.kind == "stop" and o.filled_qty == 0:
            pos.stop = tag.stop
        if o.filled_qty <= 0 or o.filled_avg_price is None:
            continue
        value = o.filled_qty * o.filled_avg_price
        if o.side == "buy":
            book.cash -= value
            if pos is None:
                pos = book.positions[tag.symbol] = BookPosition(
                    tag.symbol, o.filled_qty, value, tag.stop, tag.target, tag.plan_id, tag.day)
            else:
                pos.qty += o.filled_qty
                pos.cost += value
            pos.bought_qty += o.filled_qty
            pos.bought_cost += value
        else:
            book.cash += value
            book.sells.append((date.fromisoformat(o.submitted_at[:10]), value))
            if pos is None:
                continue
            sold = min(o.filled_qty, pos.qty)
            cost_sold = pos.cost * sold / pos.qty
            book.realized_pnl += sold * o.filled_avg_price - cost_sold
            pos.pnl += sold * o.filled_avg_price - cost_sold
            pos.sold_qty += sold
            pos.proceeds += sold * o.filled_avg_price
            pos.qty -= sold
            pos.cost -= cost_sold
            if tag.kind == "tp":
                pos.partial_done = True
                pos.stop = max(pos.stop, tag.stop)
            if pos.qty <= 1e-9:
                book.closed.append(ClosedPosition(
                    pos.symbol, pos.plan_id, pos.opened, date.fromisoformat(o.submitted_at[:10]),
                    pos.bought_cost / pos.bought_qty, pos.proceeds / pos.sold_qty, pos.bought_qty, pos.pnl))
                del book.positions[tag.symbol]
    return book
