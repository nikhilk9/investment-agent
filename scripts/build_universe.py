"""Build config/universe.txt: the ~500 most liquid US common stocks plus broad ETFs.

    python -m scripts.build_universe [--size 500]

Nikhil, 23 Dec 2026: widen from 109 names so shadow trades can reach 100 in
6 months. Candidates are Alpaca's active, tradable, fractionable US equities
on NYSE/NASDAQ/AMEX/ARCA/BATS; funds, ETFs, ETNs, preferreds, warrants,
units and rights are dropped by name and symbol. Ranked by median daily
dollar volume over the last ~60 sessions, price at least $5. Rebuild
quarterly; the list is a plain file so every run uses the same names.
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.data import _keys, fetch_daily_bars  # noqa: E402

ETFS = "SPY QQQ IWM DIA XLK XLF XLV XLE XLI XLY"
NOT_STOCK = re.compile(
    r"\b(ETF|ETN|FUND|TRUST|PORTFOLIO|INDEX|SHARES|PROSHARES|DIREXION|ISHARES|SPDR|INVESCO QQQ|"
    r"LEVERAGED|INVERSE|ULTRA|BULL|BEAR|2X|3X|NOTES?|PREFERRED|PFD|WARRANTS?|UNITS?|RIGHTS?|"
    r"DEPOSITARY SHARES? REPRESENTING|ACQUISITION CORP)\b", re.I)


def candidates() -> list[str]:
    from alpaca.trading.client import TradingClient
    from alpaca.trading.enums import AssetClass, AssetStatus
    from alpaca.trading.requests import GetAssetsRequest

    key, secret = _keys()
    assets = TradingClient(key, secret, paper=True).get_all_assets(
        GetAssetsRequest(status=AssetStatus.ACTIVE, asset_class=AssetClass.US_EQUITY))
    out = []
    for a in assets:
        exch = str(getattr(a.exchange, "value", a.exchange))
        if not (a.tradable and a.fractionable) or exch not in {"NYSE", "NASDAQ", "AMEX", "ARCA", "BATS"}:
            continue
        if not re.fullmatch(r"[A-Z]{1,5}", a.symbol) or NOT_STOCK.search(a.name or ""):
            continue
        out.append(a.symbol)
    return sorted(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", type=int, default=500)
    args = ap.parse_args()
    syms = candidates()
    print(f"{len(syms)} candidate stocks", flush=True)
    bars = fetch_daily_bars(syms, datetime.now(timezone.utc) - timedelta(days=90))
    rows = []
    for s, df in bars.items():
        if len(df) < 40:
            continue
        dv = (df["close"] * df["volume"]).tail(60).median()
        if df["close"].iloc[-1] >= 5:
            rows.append((dv, s))
    rows.sort(reverse=True)
    top = sorted(s for _, s in rows[: args.size])
    stamp = datetime.now(timezone.utc).date().isoformat()
    lines = [f"# Universe built {stamp} by scripts/build_universe.py (Nikhil, 23 Dec 2026: widen to ~{args.size}).",
             f"# Top {len(top)} US common stocks by median 60-day dollar volume (price >= $5, fractionable on Alpaca),",
             f"# smallest included ~${rows[min(args.size, len(rows)) - 1][0] / 1e6:.0f}m/day. Runtime filters still apply. Rebuild quarterly.",
             ""]
    for i in range(0, len(top), 12):
        lines.append(" ".join(top[i:i + 12]))
    lines += ["", "# Broad and sector ETFs", ETFS, ""]
    (ROOT / "config" / "universe.txt").write_text("\n".join(lines))
    print(f"wrote {len(top)} stocks + ETFs; smallest ${rows[min(args.size, len(rows)) - 1][0] / 1e6:.0f}m/day")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
