"""Morning scan: regime check, screener, trade plans, risk checks.

Writes out/plans-YYYY-MM-DD.json for the Analyst step. Usage:
    python -m scripts.scan            # uses AGENT_MODE (default dry_run)
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import indicators as ind  # noqa: E402
from agent.config import load_config  # noqa: E402
from agent.data import fetch_daily_bars, load_universe  # noqa: E402
from agent.journal import Journal  # noqa: E402
from agent.models import AccountState  # noqa: E402
from agent.planner import make_plan  # noqa: E402
from agent.risk import evaluate  # noqa: E402
from agent.screener import annotate, scan  # noqa: E402


def main() -> int:
    cfg = load_config()
    symbols = load_universe()
    start = datetime.now(timezone.utc) - timedelta(days=500)
    bars = fetch_daily_bars(symbols, start)

    spy = bars.get("SPY")
    if spy is None:
        print("ERROR: no SPY data; cannot judge the market regime", file=sys.stderr)
        return 2
    sma = ind.sma(spy["close"], cfg.setting("regime.trend_ma_days")).iloc[-1]
    regime_ok = bool(spy["close"].iloc[-1] > sma)

    signals = scan(bars, cfg) if regime_ok else []

    # Account state: in dry_run we model a $50 account with no positions.
    account = AccountState(equity=50.0, settled_cash=50.0, peak_equity=50.0, start_of_day_equity=50.0)
    from agent.broker import Broker, mode
    if mode() != "dry_run":
        account = Broker(cfg).account_state(peak_equity=50.0, start_of_day_equity=50.0, stops={}, buys_today=0)

    journal = Journal(ROOT / "data" / "journal.sqlite")
    run_id = journal.start_run("scan", mode(), cfg.settings["version"],
                               notes=f"regime_ok={regime_ok} spy={spy['close'].iloc[-1]:.2f} sma200={sma:.2f}")
    results = []
    for sig in signals:
        plan = make_plan(sig, annotate(bars[sig.symbol], cfg), cfg)
        dec = evaluate(plan, account, cfg)
        plan_id = journal.add_plan(run_id, dec)
        results.append({"plan_id": plan_id, **plan.to_dict(), "risk_approved": dec.approved,
                        "risk_reasons": dec.reasons, "notional": dec.notional})

    out_dir = ROOT / "out"
    out_dir.mkdir(exist_ok=True)
    day = datetime.now(timezone.utc).date().isoformat()
    out = {"date": day, "regime_ok": regime_ok, "run_id": run_id, "candidates": results}
    (out_dir / f"plans-{day}.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({"regime_ok": regime_ok, "candidates": len(results),
                      "risk_approved": sum(r["risk_approved"] for r in results)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
