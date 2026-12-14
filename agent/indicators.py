"""Price indicators on daily OHLCV DataFrames.

Every function expects a DataFrame indexed by date (ascending) with columns
open, high, low, close, volume, and uses only data up to each row, so it is
safe for backtesting (no look-ahead).
"""
from __future__ import annotations

import pandas as pd

REQUIRED = ("open", "high", "low", "close", "volume")


def check_bars(df: pd.DataFrame) -> None:
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"bars missing columns: {missing}")
    if not df.index.is_monotonic_increasing:
        raise ValueError("bars must be sorted by date ascending")


def sma(series: pd.Series, days: int) -> pd.Series:
    return series.rolling(days, min_periods=days).mean()


def atr(df: pd.DataFrame, days: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - prev_close).abs(), (df["low"] - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return tr.rolling(days, min_periods=days).mean()


def prior_high(df: pd.DataFrame, days: int) -> pd.Series:
    """Highest high of the `days` sessions BEFORE each row."""
    return df["high"].shift(1).rolling(days, min_periods=days).max()


def prior_low(df: pd.DataFrame, days: int) -> pd.Series:
    return df["low"].shift(1).rolling(days, min_periods=days).min()


def avg_volume(df: pd.DataFrame, days: int = 20) -> pd.Series:
    """Average volume of the `days` sessions BEFORE each row."""
    return df["volume"].shift(1).rolling(days, min_periods=days).mean()


def avg_dollar_volume(df: pd.DataFrame, days: int = 20) -> pd.Series:
    return (df["close"] * df["volume"]).rolling(days, min_periods=days).mean()


def pct_return(series: pd.Series, days: int, skip: int = 0) -> pd.Series:
    """Return over `days` sessions, ending `skip` sessions ago, in percent."""
    end = series.shift(skip)
    start = series.shift(skip + days)
    return (end / start - 1.0) * 100.0
