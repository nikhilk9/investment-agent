"""Shadow trades: every qualifying signal, played out on real prices, no money.

Nikhil, 18 Dec 2026: the $50 book can only take about 5 of the ~27 breakouts
the screener finds each month, so the pilot would need years to collect
enough trades to judge the rules. Shadow trades fix the sample size: each
signal that passes the screener and the per-trade plan checks (reward:risk,
stop distance, price) is recorded and played out with exactly the same
entry and exit rules as the backtester, regardless of the book's capacity
or cash. They are graded in R (multiples of the amount risked).

Each shadow trade also records which market filters were on the day it
appeared (SPY above its 50, 100 and 200-day averages), so the three filters
can be compared on the same live signals.

`variant_books` replays whole $50 books from the pilot start with the real
backtester, one per variant (filter and risk level), for side-by-side results.

Everything here is a pure function of daily bars, so it can be recomputed
from scratch every day and needs no stored state.
"""
from __future__ import annotations

import copy
from dataclasses import asdict, dataclass
from typing import Optional

import pandas as pd

from . import indicators as ind
from .backtest import run_backtest
from .config import Config
from .models import AccountState
from .planner import make_plan
from .risk import evaluate
from .screener import annotate, enabled_setups, passes_universe, signals_on

FILTER_DAYS = (50, 100, 200)


@dataclass
class ShadowTrade:
    symbol: str
    setup: str
    signal_day: str
    entry_day: Optional[str]
    entry: Optional[float]
    stop: float
    target: float
    status: str                  # no_fill | open | closed
    exit_day: Optional[str] = None
    exit_reason: Optional[str] = None
    r_multiple: Optional[float] = None   # realised (closed) or marked to the last close (open)
    spy_above_50: bool = False
    spy_above_100: bool = False
    spy_above_200: bool = False


def market_filters(spy: pd.DataFrame) -> pd.DataFrame:
    c = spy["close"]
    return pd.DataFrame({f"spy_above_{n}": c > ind.sma(c, n) for n in FILTER_DAYS})


def _play(a: pd.DataFrame, plan, i_sig: int, cfg: Config, cost: float) -> ShadowTrade:
    """Play one plan forward from the bar after the signal, mirroring agent.backtest."""
    ex = cfg.settings["exits"]
    idx = a.index
    base = dict(symbol=plan.symbol, setup=plan.setup, signal_day=str(idx[i_sig].date()),
                stop=plan.stop, target=plan.target)
    if i_sig + 1 >= len(a):
        return ShadowTrade(entry_day=None, entry=None, status="pending", **base)
    o = a["open"].iloc[i_sig + 1]
    if pd.isna(o) or not (plan.stop < o <= plan.entry_high):
        return ShadowTrade(entry_day=str(idx[i_sig + 1].date()), entry=None, status="no_fill", **base)
    i_in = i_sig + 1
    fill = float(o) * (1 + cost)
    risk = fill - plan.stop
    stop, frac_left, realised, partial = plan.stop, 1.0, 0.0, False

    def done(i, price, reason):
        pnl = realised + frac_left * price * (1 - cost) - fill
        return ShadowTrade(entry_day=str(idx[i_in].date()), entry=round(fill, 4), status="closed",
                           exit_day=str(idx[i].date()), exit_reason=reason,
                           r_multiple=round(pnl / risk, 3), **base)

    for i in range(i_in + 1, len(a)):
        bar = a.iloc[i]
        if pd.isna(bar["open"]):
            continue
        if bar["open"] <= stop:
            return done(i, float(bar["open"]), "stop (gap)")
        if bar["low"] <= stop:
            return done(i, stop, "trailing stop" if partial else "stop")
        if not partial and bar["high"] >= plan.target:
            frac = ex["partial_take_profit_fraction"]
            if frac >= 1.0:
                return done(i, plan.target, "target")
            realised += frac * plan.target * (1 - cost)
            frac_left -= frac
            partial = True
            stop = max(stop, fill)
        if partial and not pd.isna(bar["atr14"]):
            stop = max(stop, float(bar["close"] - ex["trail_atr_mult"] * bar["atr14"]))
        if i - i_in >= ex["max_hold_days_before_review"]:
            return done(i, float(bar["close"]), "time limit")
    last = float(a["close"].iloc[-1])
    pnl = realised + frac_left * last * (1 - cost) - fill
    return ShadowTrade(entry_day=str(idx[i_in].date()), entry=round(fill, 4), status="open",
                       r_multiple=round(pnl / risk, 3), **base)


def shadow_trades(bars: dict[str, pd.DataFrame], spy: pd.DataFrame, cfg: Config,
                  start: str, cost_bps: float = 5.0) -> list[ShadowTrade]:
    """Every signal from `start` to the last bar, ignoring the market filter (flags recorded instead).

    A symbol gets no new shadow trade while an earlier one is still pending or open,
    so one breakout is not counted again on each following day.
    """
    cost = cost_bps / 10_000.0
    flags = market_filters(spy)
    setups = enabled_setups(cfg)
    roomy = AccountState(1e9, 1e9, 1e9, 1e9)      # plan checks only, never capacity or cash
    out: list[ShadowTrade] = []
    for sym, df in bars.items():
        a = annotate(df, cfg)
        busy_until = None
        for i, d in enumerate(a.index):
            if d < pd.Timestamp(start):
                continue
            if busy_until is not None and d <= busy_until:
                continue
            if not passes_universe(a, d, cfg):
                continue
            for sig in signals_on(a, sym, d, setups)[:1]:
                plan = make_plan(sig, a, cfg)
                if not evaluate(plan, roomy, cfg).approved:
                    continue
                t = _play(a, plan, i, cfg, cost)
                f = flags.loc[d] if d in flags.index else None
                if f is not None:
                    t.spy_above_50, t.spy_above_100, t.spy_above_200 = (bool(f[f"spy_above_{n}"]) for n in FILTER_DAYS)
                out.append(t)
                if t.status in ("open", "pending"):
                    busy_until = a.index[-1]
                elif t.status == "closed":
                    busy_until = pd.Timestamp(t.exit_day)
    return sorted(out, key=lambda t: (t.signal_day, t.symbol))


def summarise(trades: list[ShadowTrade], live_filter_days: int) -> dict:
    """Results per market filter, plus the live one, on the same signals."""
    def stats(ts):
        closed = [t.r_multiple for t in ts if t.status == "closed"]
        n = len(closed)
        return {
            "signals": len(ts),
            "filled": sum(1 for t in ts if t.status in ("open", "closed")),
            "open": sum(1 for t in ts if t.status == "open"),
            "closed": n,
            "win_rate_pct": round(sum(r > 0 for r in closed) / n * 100, 1) if n else None,
            "avg_r": round(sum(closed) / n, 3) if n else None,
            "total_r": round(sum(closed), 2),
        }
    res = {"no_filter": stats(trades)}
    for n in FILTER_DAYS:
        res[f"spy_above_{n}"] = stats([t for t in trades if getattr(t, f"spy_above_{n}")])
    res["live"] = f"spy_above_{live_filter_days}"
    return res


def risk_config(cfg: Config, per_trade: float, max_position: float, total_open: float) -> Config:
    lim = copy.deepcopy(cfg.limits)
    lim["trade"]["max_loss_per_trade_pct"] = per_trade
    lim["portfolio"]["max_position_pct"] = max_position
    lim["portfolio"]["max_total_open_risk_pct"] = total_open
    return Config(lim, cfg.settings, cfg.ranges)


def variant_books(bars: dict[str, pd.DataFrame], spy: pd.DataFrame, benchmark: pd.DataFrame,
                  cfg: Config, start: str, capital: float, cost_bps: float = 5.0) -> dict:
    """Replay a $capital book per variant from `start` with the real backtester."""
    flags = market_filters(spy)
    mh = risk_config(cfg, 3.0, 35.0, 9.0)
    variants = {
        "50-day filter, 2% risk (live rules)": (cfg, flags["spy_above_50"]),
        "100-day filter, 2% risk": (cfg, flags["spy_above_100"]),
        "200-day filter, 2% risk (old rules)": (cfg, flags["spy_above_200"]),
        "50-day filter, medium-high risk (3%, 35% cap, 9% total)": (mh, flags["spy_above_50"]),
    }
    end = str(spy.index[-1].date())
    bm = benchmark["close"].loc[start:end]
    out = {"window": [start, end],
           "benchmark_return_pct": round((bm.iloc[-1] / bm.iloc[0] - 1) * 100, 2) if len(bm) > 1 else 0.0,
           "variants": {}}
    if len(spy.loc[start:end]) < 2:
        return out
    for name, (vcfg, reg) in variants.items():
        r = run_backtest(bars, spy, vcfg, start, end, initial_equity=capital,
                         cost_bps=cost_bps, regime_series=reg)
        eq = r.equity
        out["variants"][name] = {
            "equity": round(float(eq.iloc[-1]), 2),
            "return_pct": round((eq.iloc[-1] / eq.iloc[0] - 1) * 100, 2),
            "max_drawdown_pct": round(float(((eq - eq.cummax()) / eq.cummax()).min() * -100), 2),
            "closed_trades": int(len(r.trades)) - int((r.trades["exit_reason"] == "end of test").sum()) if len(r.trades) else 0,
        }
    return out


def to_rows(trades: list[ShadowTrade]) -> list[dict]:
    return [asdict(t) for t in trades]
