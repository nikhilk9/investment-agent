"""Screener: finds the four named setups.

Setups (see design doc, module 3):
  breakout            close clears the prior N-day high on above-average volume
  pullback            uptrend (50 > 200 day average) dips to the 50-day and holds
  momentum            strong 6-month return (skipping the last month), above 50-day
  trend_continuation  new 20-day high while the 50-day average is rising

Reversal setups are deliberately NOT included in the pilot.

`annotate` adds signal columns to a bars DataFrame using only data available
at each row's close, so the same code drives live scans and backtests.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import indicators as ind
from .config import Config
from .models import Signal

SETUPS = ("breakout", "pullback", "momentum", "trend_continuation")


def enabled_setups(cfg: Config) -> tuple[str, ...]:
    """Setups allowed to produce trades (settings `screener.enabled_setups`).

    All four are still computed so the journal can track what the disabled
    ones would have done; only enabled ones become signals.
    """
    names = cfg.settings["screener"].get("enabled_setups", list(SETUPS))
    unknown = set(names) - set(SETUPS)
    if unknown:
        raise ValueError(f"unknown setups in screener.enabled_setups: {sorted(unknown)}")
    return tuple(n for n in SETUPS if n in names)


def annotate(df: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    ind.check_bars(df)
    s = cfg.settings["screener"]
    out = df.copy()
    close = out["close"]

    sma50 = ind.sma(close, s["pullback"]["trend_ma_days"])
    sma200 = ind.sma(close, s["pullback"]["long_ma_days"])
    out["sma50"] = sma50
    out["sma200"] = sma200
    out["atr14"] = ind.atr(out, 14)
    out["dollar_vol20"] = ind.avg_dollar_volume(out, 20)
    # Relative strength: 3-month return. Used as the common ranking score.
    out["rs_score"] = ind.pct_return(close, 63)

    # Breakout
    b = s["breakout"]
    level = ind.prior_high(out, b["lookback_days"])
    vol_ok = out["volume"] > b["volume_mult"] * ind.avg_volume(out, 20)
    out["sig_breakout"] = (close > level) & vol_ok & (close > sma50)
    out["sup_breakout"] = level

    # Pullback
    p = s["pullback"]
    tol = p["touch_tolerance_pct"] / 100.0
    uptrend = (sma50 > sma200) & (close > sma200)
    touched = out["low"] <= sma50 * (1 + tol)
    held = close >= sma50
    out["sig_pullback"] = uptrend & touched & held
    out["sup_pullback"] = np.minimum(out["low"].rolling(5).min(), sma50)

    # Momentum
    m = s["momentum"]
    mom = ind.pct_return(close, m["lookback_days"], skip=m["skip_recent_days"])
    out["mom_ret"] = mom
    out["sig_momentum"] = (mom >= m["min_return_pct"]) & (close > sma50) & (sma50 > sma200)
    out["sup_momentum"] = ind.prior_low(out, 20)

    # Trend continuation
    t = s["trend_continuation"]
    ma = ind.sma(close, t["ma_days"])
    rising = ma > ma.shift(10)
    new_high = out["high"] >= ind.prior_high(out, t["higher_high_days"])
    out["sig_trend_continuation"] = new_high & rising & (close > ma) & ~out["sig_breakout"]
    out["sup_trend_continuation"] = ind.prior_low(out, 10)

    for name in SETUPS:
        out[f"sig_{name}"] = out[f"sig_{name}"].fillna(False).astype(bool)
    return out


def signals_on(annotated: pd.DataFrame, symbol: str, row_label,
               setups: tuple[str, ...] = SETUPS) -> list[Signal]:
    """Signals for one symbol on one date (a row of an annotated frame)."""
    row = annotated.loc[row_label]
    found: list[Signal] = []
    if pd.isna(row["rs_score"]) or pd.isna(row["sma200"]):
        return found
    for name in setups:
        if bool(row[f"sig_{name}"]):
            support = row[f"sup_{name}"]
            if pd.isna(support) or support <= 0 or support >= row["close"]:
                continue
            found.append(
                Signal(
                    symbol=symbol,
                    setup=name,
                    asof=pd.Timestamp(row_label).date(),
                    price=float(row["close"]),
                    score=float(row["rs_score"]),
                    support=float(support),
                )
            )
    return found


def passes_universe(annotated: pd.DataFrame, row_label, cfg: Config) -> bool:
    row = annotated.loc[row_label]
    min_price = cfg.limit("filters.min_price")
    min_dv = cfg.setting("universe.min_avg_dollar_volume")
    return bool(
        row["close"] >= min_price
        and not pd.isna(row["dollar_vol20"])
        and row["dollar_vol20"] >= min_dv
    )


def scan(bars: dict[str, pd.DataFrame], cfg: Config) -> list[Signal]:
    """Scan the latest bar of every symbol and return the top N signals.

    One signal per symbol (its best setup), ranked by relative strength.
    """
    best: dict[str, Signal] = {}
    for symbol, df in bars.items():
        if len(df) < 210:
            continue
        a = annotate(df, cfg)
        last = a.index[-1]
        if not passes_universe(a, last, cfg):
            continue
        for sig in signals_on(a, symbol, last, enabled_setups(cfg)):
            if symbol not in best or sig.score > best[symbol].score:
                best[symbol] = sig
    ranked = sorted(best.values(), key=lambda s: s.score, reverse=True)
    return ranked[: cfg.setting("screener.top_n")]
