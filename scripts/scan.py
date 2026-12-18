"""Morning scan: regime check, screener, trade plans, risk checks.

    python -m scripts.scan            # uses AGENT_MODE (default dry_run)

Writes <state>/plans/plans-YYYY-MM-DD.json and prints a plain summary.
In paper/live mode the risk checks use the agent's own book (pilot capital
plus its own P&L), never the rest of the broker account.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import indicators as ind  # noqa: E402
from agent.broker import AgentOrders, Broker, mode  # noqa: E402
from agent.config import load_config  # noqa: E402
from agent.data import fetch_daily_bars, load_universe  # noqa: E402
from agent.journal import Journal  # noqa: E402
from agent.models import AccountState  # noqa: E402
from agent.pilot import account_state, latest_prices, load_book, state_dir, today_utc  # noqa: E402
from agent.planner import make_plan  # noqa: E402
from agent.risk import evaluate  # noqa: E402
from agent.screener import annotate, scan  # noqa: E402


def main() -> int:
    cfg = load_config()
    m = mode()
    symbols = load_universe()
    bars = fetch_daily_bars(symbols, datetime.now(timezone.utc) - timedelta(days=500))

    spy = bars.get("SPY")
    if spy is None:
        print("ERROR: no SPY data; cannot judge the market regime", file=sys.stderr)
        return 2
    sma = ind.sma(spy["close"], cfg.setting("regime.trend_ma_days")).iloc[-1]
    spy_close = float(spy["close"].iloc[-1])
    regime_ok = bool(spy_close > sma)

    journal = Journal(state_dir() / "journal.sqlite")
    skip: set[str] = set()
    if m == "dry_run":
        capital = cfg.limit("account.pilot_capital")
        account = AccountState(capital, capital, capital, capital)
    else:
        ao = AgentOrders(Broker(cfg))
        book = load_book(ao, cfg)
        prices = latest_prices(list(book.positions))
        buys_today = sum(1 for f in ao.facts()
                         if f.client_order_id.startswith("ia:buy:") and f.submitted_at[:10] == today_utc().isoformat())
        account = account_state(book, prices, journal, buys_today)
        # Never trade a symbol the account already holds outside the agent's book.
        skip = ao.outside_positions() - set(book.positions)

    signals = [s for s in scan(bars, cfg) if s.symbol not in skip] if regime_ok else []
    run_id = journal.start_run("scan", m, cfg.settings["version"],
                               notes=f"regime_ok={regime_ok} spy={spy_close:.2f} sma{cfg.setting('regime.trend_ma_days')}={sma:.2f}")
    results = []
    for sig in signals:
        plan = make_plan(sig, annotate(bars[sig.symbol], cfg), cfg)
        dec = evaluate(plan, account, cfg)
        plan_id = journal.add_plan(run_id, dec)
        results.append({"plan_id": plan_id, **plan.to_dict(), "risk_approved": dec.approved,
                        "risk_reasons": dec.reasons, "notional": dec.notional})

    day = today_utc().isoformat()
    out = {"date": day, "mode": m, "regime_ok": regime_ok, "spy_close": spy_close,
           "spy_sma200": round(float(sma), 2),  # name kept for old readers; it is the regime average
           "regime_ma_days": cfg.setting("regime.trend_ma_days"), "spy_regime_ma": round(float(sma), 2), "run_id": run_id,
           "account_equity": round(account.equity, 2), "settled_cash": round(account.settled_cash, 2),
           "open_positions": [p.symbol for p in account.positions], "candidates": results}
    plans_dir = state_dir() / "plans"
    plans_dir.mkdir(exist_ok=True)
    (plans_dir / f"plans-{day}.json").write_text(json.dumps(out, indent=2))

    print(f"{day} mode={m} pilot equity ${account.equity:.2f}, settled cash ${account.settled_cash:.2f}")
    if not regime_ok:
        print(f"No buys: SPY {spy_close:.2f} is below its {cfg.setting('regime.trend_ma_days')}-day average {sma:.2f}.")
    ok = [r for r in results if r["risk_approved"]]
    for r in results:
        flag = "READY" if r["risk_approved"] else "blocked: " + "; ".join(r["risk_reasons"])
        print(f"  plan {r['plan_id']}: {r['symbol']} {r['setup']} buy up to {r['entry_high']:.2f}, "
              f"stop {r['stop']:.2f}, target {r['target']:.2f}, ${r['notional']:.2f}  [{flag}]")
    print(json.dumps({"regime_ok": regime_ok, "candidates": len(results), "risk_approved": len(ok)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
