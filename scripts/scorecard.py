"""Pilot scorecard: the agent's paper book against the index fund benchmark.

    python -m scripts.scorecard

Reads daily snapshots from the journal (written by scripts.manage) and the
closed positions rebuilt from Alpaca, applies limits.yaml `pilot_gate`, prints
the verdict and writes it to <state>/scorecard.json for the weekly report.
"""
from __future__ import annotations

import json
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.broker import AgentOrders, Broker, mode  # noqa: E402
from agent.config import load_config  # noqa: E402
from agent.journal import Journal  # noqa: E402
from agent.pilot import load_book, state_dir  # noqa: E402
from agent.scorecard import ClosedTrade, Gate, Point, score  # noqa: E402


def main() -> int:
    cfg = load_config()
    gate = Gate(**cfg.limit("pilot_gate"))
    journal = Journal(state_dir() / "journal.sqlite")
    rows = journal.snapshots(mode(), gate.benchmark)
    points = [Point(date.fromisoformat(r["day"]), float(r["equity"]), float(r["benchmark_close"]))
              for r in rows if r["benchmark_close"] is not None]
    book = load_book(AgentOrders(Broker(cfg)), cfg)
    trades = [ClosedTrade(c.entry_price, c.exit_price, c.qty, c.pnl) for c in book.closed]
    sc = score(points, trades, gate)

    print(f"Pilot scorecard ({mode()}), {sc.start} to {sc.end}, {sc.days} days: {sc.status.upper()}")
    print(f"  Agent after est. costs ${sc.est_costs:.2f}: {sc.agent_return_pct:+.2f}%, "
          f"max drawdown {sc.agent_max_dd_pct:.2f}%")
    print(f"  {gate.benchmark} (stand-in for the ISA global fund): {sc.benchmark_return_pct:+.2f}%, "
          f"max drawdown {sc.benchmark_max_dd_pct:.2f}%")
    wr = "n/a" if sc.win_rate_pct is None else f"{sc.win_rate_pct:.0f}%"
    print(f"  Closed trades {sc.closed_trades}, win rate {wr}")
    for r in sc.reasons:
        print(f"  - {r}")
    out = asdict(sc)
    out.update(start=str(sc.start), end=str(sc.end), benchmark=gate.benchmark)
    (state_dir() / "scorecard.json").write_text(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
