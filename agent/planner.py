"""Trade planner: turns a Signal into a written TradePlan.

Levels come from price data (rules). The Analyst (Claude) later fills in the
thesis, main risk, invalidation and confidence in plain words.

Stop (settings version 2): start from the setup's support level less a small
buffer, then keep the distance from the top of the entry zone between
`min_stop_atr` and `max_stop_atr` times the 14-day ATR. Too tight and normal
daily noise stops us out; too wide and the position becomes tiny or fails
the 8% hard limit. Support-based stops for momentum and trend setups were
usually far too wide (v1 backtest), which is why this clamp exists.

Target: the nearest prior high above the entry zone (real resistance). If
there is none (the stock is at new highs), aim for `blue_sky_target_r` times
the risk. If resistance is closer than 2x the risk the risk manager rejects
the plan, which is intended: we do not buy just under a ceiling.
"""
from __future__ import annotations

import pandas as pd

from .config import Config
from .models import Signal, TradePlan


def stop_level(entry_high: float, support: float, atr: float, p: dict) -> tuple[float, str]:
    structural = support * (1 - p["stop_buffer_pct"] / 100.0)
    if pd.isna(atr) or atr <= 0:
        return structural, "support"
    widest = entry_high - p["max_stop_atr"] * atr
    tightest = entry_high - p["min_stop_atr"] * atr
    if structural < widest:
        return widest, f"{p['max_stop_atr']}x ATR (support too far)"
    if structural > tightest:
        return tightest, f"{p['min_stop_atr']}x ATR (support too close)"
    return structural, "support"


def make_plan(signal: Signal, annotated: pd.DataFrame, cfg: Config) -> TradePlan:
    p = cfg.settings["planner"]
    hist = annotated.loc[: pd.Timestamp(signal.asof)]
    atr = float(hist["atr14"].iloc[-1])

    entry_low = signal.price
    entry_high = round(signal.price * (1 + p["entry_zone_pct"] / 100.0), 4)
    stop, stop_basis = stop_level(entry_high, signal.support, atr, p)
    stop = round(stop, 4)
    risk = entry_high - stop

    window = hist["high"].iloc[-p["target_lookback_days"] - 1 : -1]
    above = window[window > entry_high * 1.01]
    if len(above) > 0:
        target = float(above.min())
        basis = "resistance"
    else:
        target = entry_high + p["blue_sky_target_r"] * risk
        basis = f"{p['blue_sky_target_r']}x risk (no resistance overhead)"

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
        invalidation=f"Close below stop {stop:.2f} ({stop_basis}). Target basis: {basis}.",
    )
