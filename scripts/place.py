"""Record Nikhil's answer on a plan and, if approved, place the buy.

    python -m scripts.place --plan-id 12 --decision approve
    python -m scripts.place --plan-id 12 --decision reject --note "earnings next week"

The buy is a DAY limit order at the top of the entry zone, so it can only
fill inside the plan. Risk checks are re-run on the agent's book first.
The stop order is placed by `scripts.manage` once the buy has filled.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.book import make_tag  # noqa: E402
from agent.broker import AgentOrders, Broker, mode  # noqa: E402
from agent.config import load_config  # noqa: E402
from agent.journal import Journal  # noqa: E402
from agent.models import TradePlan  # noqa: E402
from agent.pilot import account_state, latest_prices, load_book, state_dir, today_utc  # noqa: E402
from agent.risk import evaluate  # noqa: E402


def find_plan(plan_id: int) -> dict:
    for f in sorted((state_dir() / "plans").glob("plans-*.json"), reverse=True):
        for c in json.loads(f.read_text())["candidates"]:
            if c["plan_id"] == plan_id:
                return c
    raise SystemExit(f"plan {plan_id} not found in {state_dir() / 'plans'}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan-id", type=int, required=True)
    ap.add_argument("--decision", choices=["approve", "reject", "watchlist"], required=True)
    ap.add_argument("--note", default="")
    args = ap.parse_args()

    cfg = load_config()
    journal = Journal(state_dir() / "journal.sqlite")
    c = find_plan(args.plan_id)
    journal.record_human_decision(args.plan_id, args.decision, args.note)
    if args.decision != "approve":
        print(f"plan {args.plan_id} {c['symbol']}: recorded '{args.decision}', no order")
        return 0
    if date.fromisoformat(c["asof"]) < today_utc() - timedelta(days=4):
        print(f"REFUSED: plan {args.plan_id} is from {c['asof']}, too old; wait for a fresh scan")
        return 1

    plan = TradePlan(c["symbol"], c["setup"], date.fromisoformat(c["asof"]), c["entry_low"],
                     c["entry_high"], c["stop"], c["target"], c.get("invalidation", ""))
    ao = AgentOrders(Broker(cfg))
    if ao.open_orders(plan.symbol):
        print(f"REFUSED: there is already an open agent order for {plan.symbol}")
        return 1
    book = load_book(ao, cfg)
    prices = latest_prices(list(book.positions) + [plan.symbol])
    buys_today = sum(1 for f in ao.facts()
                     if f.client_order_id.startswith("ia:buy:") and f.submitted_at[:10] == today_utc().isoformat())
    dec = evaluate(plan, account_state(book, prices, journal, buys_today), cfg)
    price = prices[plan.symbol]
    drift = abs(price - plan.entry_mid) / plan.entry_mid * 100
    problems = list(dec.reasons) if not dec.approved else []
    if drift > cfg.limit("execution.max_price_drift_pct"):
        problems.append(f"price {price:.2f} moved {drift:.1f}% from the plan")
    if price <= plan.stop:
        problems.append(f"price {price:.2f} is at or below the stop")
    if problems:
        journal.add_order(args.plan_id, plan.symbol, "buy", "refused", reason="; ".join(problems))
        print(f"REFUSED {plan.symbol}: " + "; ".join(problems))
        return 1

    qty = dec.notional / plan.entry_high
    tag = make_tag("buy", args.plan_id, plan.symbol, plan.stop, plan.target, today_utc())
    order = ao.limit_buy(plan.symbol, qty, plan.entry_high, tag)
    journal.add_order(args.plan_id, plan.symbol, "buy", str(order.status.value), notional=dec.notional,
                      qty=qty, broker_order_id=str(order.id), reason=f"{mode()} limit {plan.entry_high:.2f}")
    print(f"PLACED {mode()} buy {plan.symbol}: {qty:.6f} shares (~${dec.notional:.2f}) limit "
          f"{plan.entry_high:.2f}, stop {plan.stop:.2f}, target {plan.target:.2f}; status {order.status.value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
