"""Sell part or all of an agent position after Nikhil approves.

    python -m scripts.sell --symbol AMD --action tp     # take partial profit
    python -m scripts.sell --symbol AMD --action exit   # close the position

Cancels the symbol's stop order, sends a DAY market sell for the agent's
shares only, then places a stop for anything left (at breakeven or better
after a partial take).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.book import make_tag  # noqa: E402
from agent.broker import AgentOrders, Broker, mode  # noqa: E402
from agent.config import load_config  # noqa: E402
from agent.journal import Journal  # noqa: E402
from agent.pilot import load_book, state_dir, today_utc  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--action", choices=["tp", "exit"], required=True)
    args = ap.parse_args()

    cfg = load_config()
    ao = AgentOrders(Broker(cfg))
    book = load_book(ao, cfg)
    p = book.positions.get(args.symbol.upper())
    if p is None:
        print(f"REFUSED: the agent holds no {args.symbol.upper()}")
        return 1
    frac = cfg.settings["exits"]["partial_take_profit_fraction"] if args.action == "tp" else 1.0
    qty = p.qty * frac
    new_stop = max(p.stop, p.entry_price) if args.action == "tp" else p.stop
    ao.cancel(kinds=("stop",), symbol=p.symbol)
    order = ao.market_sell(p.symbol, qty, make_tag(args.action, p.plan_id, p.symbol, new_stop, p.target, today_utc()))
    Journal(state_dir() / "journal.sqlite").add_order(
        p.plan_id, p.symbol, "sell", str(order.status.value), qty=qty, broker_order_id=str(order.id),
        reason=f"{mode()} {args.action}")
    print(f"SOLD ({order.status.value}) {qty:.6f} {p.symbol} [{args.action}]")
    rest = p.qty - qty
    if rest > 1e-6:
        ao.stop_sell(p.symbol, rest, new_stop, make_tag("stop", p.plan_id, p.symbol, new_stop, p.target, today_utc()))
        print(f"stop for the remaining {rest:.6f} shares at {new_stop:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
