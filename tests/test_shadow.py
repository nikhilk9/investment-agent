from datetime import date

import pandas as pd

from agent.models import TradePlan
from agent.shadow import ShadowTrade, _play, market_filters, summarise


def frame(rows):
    idx = pd.bdate_range("2027-01-04", periods=len(rows))
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)
    df["atr14"] = 1.0
    return df


def plan(stop=95.0, target=110.0, high=101.0):
    return TradePlan("AAA", "breakout", date(2027, 1, 4), 100.0, high, stop, target, "", "", "")


def test_stop_loses_about_one_r(cfg):
    a = frame([(100, 100, 100, 100), (100, 101, 99, 100), (99, 99, 94, 95)])
    t = _play(a, plan(), 0, cfg, 0.0)
    assert t.status == "closed" and t.exit_reason == "stop"
    assert abs(t.r_multiple + 1.0) < 1e-9


def test_gap_below_stop_fills_at_open(cfg):
    a = frame([(100, 100, 100, 100), (100, 101, 99, 100), (90, 91, 89, 90)])
    t = _play(a, plan(), 0, cfg, 0.0)
    assert t.exit_reason == "stop (gap)" and abs(t.r_multiple + 2.0) < 1e-9


def test_partial_at_target_then_breakeven_stop(cfg):
    # half sold at 110 (+2R on half), rest stopped at breakeven 100 -> +1R
    a = frame([(100, 100, 100, 100), (100, 101, 99, 100), (105, 111, 104, 106), (101, 101, 99, 99)])
    a["atr14"] = 10.0          # trail (close - 2.5 ATR) stays below breakeven
    t = _play(a, plan(), 0, cfg, 0.0)
    assert t.status == "closed" and t.exit_reason == "trailing stop"
    assert abs(t.r_multiple - 1.0) < 1e-9


def test_no_fill_when_open_above_entry_zone(cfg):
    a = frame([(100, 100, 100, 100), (103, 104, 102, 103)])
    assert _play(a, plan(), 0, cfg, 0.0).status == "no_fill"


def test_open_trade_marked_to_last_close(cfg):
    a = frame([(100, 100, 100, 100), (100, 101, 99, 100), (100, 103, 99, 102.5)])
    t = _play(a, plan(), 0, cfg, 0.0)
    assert t.status == "open" and abs(t.r_multiple - 0.5) < 1e-9


def test_market_filters_and_summary(bars_factory):
    spy = bars_factory([100.0] * 199 + [120.0])
    f = market_filters(spy)
    assert bool(f["spy_above_200"].iloc[-1]) and not bool(f["spy_above_50"].iloc[0])
    mk = lambda r, on: ShadowTrade("A", "breakout", "d", "d", 1.0, 0.9, 1.2, "closed", r_multiple=r,  # noqa: E731
                                   spy_above_50=on)
    s = summarise([mk(1.0, True), mk(-1.0, False), mk(2.0, True)], 50)
    assert s["no_filter"]["closed"] == 3 and s["spy_above_50"]["closed"] == 2
    assert s["spy_above_50"]["avg_r"] == 1.5 and s["live"] == "spy_above_50"
