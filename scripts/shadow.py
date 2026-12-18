"""Shadow trades and variant books for the paper pilot (Nikhil, 18 Dec 2026).

    python -m scripts.shadow

Recomputes, from daily bars since limits.yaml pilot_gate.start:
  * every qualifying breakout as a shadow trade (no money, same rules),
    with results split by market filter (SPY above its 50/100/200-day average);
  * a $50 book per variant (filters, and medium-high risk) replayed with the
    real backtester, next to the benchmark.
Writes <state>/shadow.json (read by scripts.scorecard) and prints a summary.
Places no orders and touches no broker account.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.config import load_config  # noqa: E402
from agent.data import fetch_daily_bars, load_universe  # noqa: E402
from agent.pilot import state_dir  # noqa: E402
from agent.shadow import shadow_trades, summarise, to_rows, variant_books  # noqa: E402


def main() -> int:
    cfg = load_config()
    gate = cfg.limit("pilot_gate")
    start = gate["start"]
    bench_sym = gate["benchmark"]
    since = datetime.fromisoformat(start).replace(tzinfo=timezone.utc) - timedelta(days=500)
    bars = fetch_daily_bars(sorted(set(load_universe()) | {"SPY", bench_sym}), since)
    if "SPY" not in bars or bench_sym not in bars:
        print("ERROR: missing SPY or benchmark data", file=sys.stderr)
        return 2
    spy, bench = bars["SPY"], bars[bench_sym]
    stocks = {s: d for s, d in bars.items() if s not in ("SPY", bench_sym)}

    live = int(cfg.setting("regime.trend_ma_days"))
    trades = shadow_trades(stocks, spy, cfg, start, gate["cost_bps_per_side"])
    summary = summarise(trades, live)
    books = variant_books(stocks, spy, bench, cfg, start, cfg.limit("account.pilot_capital"),
                          gate["cost_bps_per_side"])
    out = {"asof": str(spy.index[-1].date()), "start": start, "live_filter": f"spy_above_{live}",
           "summary": summary, "variant_books": books, "trades": to_rows(trades)}
    (state_dir() / "shadow.json").write_text(json.dumps(out, indent=2, default=str))

    print(f"Shadow trades since {start} (as of {out['asof']}), live filter: SPY above {live}-day average")
    for key in ("no_filter", "spy_above_50", "spy_above_100", "spy_above_200"):
        s = summary[key]
        tag = "  <- live" if key == summary["live"] else ""
        avg = "n/a" if s["avg_r"] is None else f"{s['avg_r']:+.2f}R"
        wr = "n/a" if s["win_rate_pct"] is None else f"{s['win_rate_pct']:.0f}%"
        print(f"  {key:14s} signals {s['signals']:3d}, filled {s['filled']:3d}, open {s['open']:2d}, "
              f"closed {s['closed']:3d}, win {wr}, avg {avg}, total {s['total_r']:+.1f}R{tag}")
    print(f"$50 books since {start}; {bench_sym} {books['benchmark_return_pct']:+.2f}%:")
    for name, v in books["variants"].items():
        print(f"  {name}: ${v['equity']:.2f} ({v['return_pct']:+.2f}%), worst drop {v['max_drawdown_pct']:.2f}%, "
              f"closed trades {v['closed_trades']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
