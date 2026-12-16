"""Daily position care for the pilot (paper/live).

    python -m scripts.manage              # before the open, every weekday
    python -m scripts.manage --stops-only # after a new buy fills

1. Records today's pilot equity (for the 5% daily and 15% drawdown halts).
2. Cancels yesterday's agent stop orders and places today's DAY stop for
   every agent position. Stop exits are automatic (limits.yaml).
3. After a partial profit-take the stop trails: max(stop, entry,
   close - trail_atr_mult x ATR). It never moves down.
4. Lists exits that need Nikhil's approval: target reached (sell part) and
   holding period reached (sell all). Run scripts.sell once he agrees.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import indicators as ind  # noqa: E402
from agent.book import make_tag  # noqa: E402
from agent.broker import AgentOrders, Broker, mode  # noqa: E402
from agent.config import load_config  # noqa: E402
from agent.data import fetch_daily_bars  # noqa: E402
from agent.journal import Journal  # noqa: E402
from agent.pilot import latest_prices, load_book, state_dir, today_utc  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stops-only", action="store_true")
    args = ap.parse_args()

    cfg = load_config()
    ex = cfg.settings["exits"]
    ao = AgentOrders(Broker(cfg))
    journal = Journal(state_dir() / "journal.sqlite")
    book = load_book(ao, cfg)
    syms = list(book.positions)
    bench = cfg.limit("pilot_gate.benchmark")
    prices = latest_prices(syms + [bench])
    equity = book.equity(prices)
    day = today_utc().isoformat()
    if not args.stops_only:
        if bench not in prices:
            print(f"ERROR: no {bench} price; today's scorecard snapshot is missing", file=sys.stderr)
        journal.snapshot(day, equity, book.cash, prices.get(bench), mode(), bench)

    bars = fetch_daily_bars(syms, datetime.now(timezone.utc) - timedelta(days=60)) if syms else {}
    cancelled = ao.cancel(kinds=("stop",))
    proposals, lines = [], []
    for s, p in book.positions.items():
        df = bars.get(s)
        stop = p.stop
        if p.partial_done and df is not None and len(df) > 15:
            atr = float(ind.atr(df, 14).iloc[-1])
            stop = max(stop, p.entry_price, float(df["close"].iloc[-1]) - ex["trail_atr_mult"] * atr)
        tag = make_tag("stop", p.plan_id, s, stop, p.target, today_utc())
        ao.stop_sell(s, p.qty, stop, tag)
        held = (today_utc() - p.opened).days
        lines.append(f"  {s}: {p.qty:.6f} sh, cost {p.entry_price:.2f}, now {prices.get(s, float('nan')):.2f}, "
                     f"stop {stop:.2f}, target {p.target:.2f}, held {held} days")
        if args.stops_only or df is None or df.empty:
            continue
        last = df.iloc[-1]
        if not p.partial_done and float(last["high"]) >= p.target:
            proposals.append({"symbol": s, "action": "tp", "fraction": ex["partial_take_profit_fraction"],
                              "why": f"reached target {p.target:.2f} (high {float(last['high']):.2f})"})
        trading_days = len(df.loc[str(p.opened):]) - 1
        if trading_days >= ex["max_hold_days_before_review"]:
            proposals.append({"symbol": s, "action": "exit", "fraction": 1.0,
                              "why": f"held {trading_days} trading days (limit {ex['max_hold_days_before_review']})"})

    (state_dir() / "plans").mkdir(exist_ok=True)
    (state_dir() / "plans" / f"exits-{day}.json").write_text(json.dumps(proposals, indent=2))
    print(f"{day} mode={mode()} pilot equity ${equity:.2f}, cash ${book.cash:.2f}, "
          f"realized P&L ${book.realized_pnl:.2f}; replaced {cancelled} old stop orders")
    print("\n".join(lines) if lines else "  no open positions")
    for pr in proposals:
        print(f"  NEEDS APPROVAL: {pr['action']} {pr['symbol']} ({pr['why']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
