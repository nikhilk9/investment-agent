"""Backtest the four setups on Alpaca daily bars.

    python -m scripts.backtest --start 2016-01-01 --tune-end 2021-12-31 --end 2025-12-31

Reports two windows: the tuning years and the later out-of-sample years.
A setup goes to paper trading only if it beats SPY buy-and-hold after costs
in the out-of-sample window (design doc, module 12).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.backtest import run_backtest  # noqa: E402
from agent.config import load_config  # noqa: E402
from agent.data import cache_bars, fetch_daily_bars, load_cached_bars, load_universe  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2016-01-01")
    ap.add_argument("--tune-end", default="2021-12-31")
    ap.add_argument("--end", default="2025-12-31")
    ap.add_argument("--cost-bps", type=float, default=5.0)
    ap.add_argument("--refresh", action="store_true", help="re-download bars")
    ap.add_argument("--feed", default=os.environ.get("ALPACA_DATA_FEED", "sip"),
                    help="sip (default: full history from 2016, free for data older than 15 min) or iex (only from late 2018)")
    ap.add_argument("--window", choices=["tuning", "out_of_sample", "both"], default="both",
                    help="run only the tuning years while changing rules; look at out_of_sample once at the end")
    args = ap.parse_args()

    os.environ["ALPACA_DATA_FEED"] = args.feed
    cfg = load_config()
    cache = ROOT / "data" / "bars"
    if args.refresh or not any(cache.glob("*.csv")):
        warmup = datetime.fromisoformat(args.start).replace(tzinfo=timezone.utc).replace(year=int(args.start[:4]) - 1)
        bars = fetch_daily_bars(load_universe(), warmup)
        cache_bars(bars, cache)
    else:
        bars = load_cached_bars(cache)

    spy = bars["SPY"]
    stocks = {s: df for s, df in bars.items() if s != "SPY"}
    report = {}
    for label, (a, b) in {"tuning": (args.start, args.tune_end),
                          "out_of_sample": (args.tune_end, args.end)}.items():
        if args.window not in ("both", label):
            continue
        res = run_backtest(stocks, spy, cfg, a, b, cost_bps=args.cost_bps)
        report[label] = {"window": [a, b], **res.metrics()}
    out = ROOT / "out" / f"backtest-{args.window}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str))
    print(json.dumps(report, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
