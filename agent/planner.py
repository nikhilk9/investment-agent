"""Trade planner: turns a Signal into a written TradePlan.

Levels come from price data (rules). The Analyst (Claude) later fills in the
thesis, main risk, invalidation and confidence in plain words.
"""
from __future__ import annotations

import pandas as pd

from .config import Config
from .models import Signal, TradePlan


def make_plan(signal: Signal, annotated: pd.DataFrame, cfg: Config) -> TradePlan:
    p = cfg.settings["planner"]
    entry_low = signal.price
    entry_high = round(signal.price * (1 + p["entry_zone_pct"] / 100.0), 4)
    stop = round(signal.support * (1 - p["stop_buffer_pct"] / 100.0), 4)

    # Target: the nearest prior high above the entry zone within the lookback.
    hist = annotated.loc[: pd.Timestamp(signal.asof)]
    window = hist["high"].iloc[-p["target_lookback_days"] - 1 : -1]
    above = window[window > entry_high * 1.01]
    if len(above) > 0:
        target = float(above.min())
        basis = "resistance"
    else:
        # At or near new highs there is no overhead resistance: use 3 x ATR.
        atr = float(hist["atr14"].iloc[-1])
        target = entry_high + 3.0 * atr
        basis = "3x ATR (no resistance overhead)"

    return TradePlan(
        symbol=signal.symbol,
        setup=signal.setup,
        asof=signal.asof,
        entry_low=round(entry_low, 4),
        entry_high=entry_high,
        stop=stop,
        target=round(target, 4),
        thesis="",
        main_risk="",
        invalidation=f"Close below stop {stop:.2f}. Target basis: {basis}.",
    )
