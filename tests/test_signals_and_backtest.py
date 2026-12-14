import numpy as np
import pandas as pd
import pytest

from agent.backtest import run_backtest
from agent.journal import Journal
from agent.planner import make_plan
from agent.screener import annotate, scan, signals_on


def trend_with_breakout(n=300):
    rng = np.random.default_rng(0)
    base = 50 * np.cumprod(1 + 0.0015 + rng.normal(0, 0.01, n))
    # Flat base for 40 days, then a sharp breakout on heavy volume
    base[-45:-5] = base[-46]
    base[-5:] = base[-46] * np.array([1.0, 1.0, 1.0, 1.0, 1.06])
    vol = np.full(n, 2_000_000.0)
    vol[-1] = 6_000_000.0
    return base, vol


def test_breakout_detected(cfg, bars_factory):
    closes, vol = trend_with_breakout()
    df = bars_factory(closes, volume=vol)
    a = annotate(df, cfg)
    sigs = signals_on(a, "AAA", a.index[-1])
    assert "breakout" in {s.setup for s in sigs}


def test_no_lookahead(cfg, bars_factory):
    closes, vol = trend_with_breakout()
    df = bars_factory(closes, volume=vol)
    full = annotate(df, cfg)
    cut = annotate(df.iloc[:-20], cfg)
    cols = ["sig_breakout", "sig_pullback", "sig_momentum", "sig_trend_continuation", "rs_score"]
    pd.testing.assert_frame_equal(full.loc[cut.index, cols], cut[cols])


def test_plan_levels(cfg, bars_factory):
    closes, vol = trend_with_breakout()
    df = bars_factory(closes, volume=vol)
    a = annotate(df, cfg)
    sig = [s for s in signals_on(a, "AAA", a.index[-1]) if s.setup == "breakout"][0]
    p = make_plan(sig, a, cfg)
    assert p.stop < p.entry_low <= p.entry_high
    assert p.target > p.entry_high


def test_scan_ranks_and_limits(cfg, bars_factory):
    closes, vol = trend_with_breakout()
    bars = {f"S{i}": bars_factory(closes * (1 + i / 100), volume=vol) for i in range(3)}
    out = scan(bars, cfg)
    assert 1 <= len(out) <= cfg.setting("screener.top_n")
    assert [s.score for s in out] == sorted([s.score for s in out], reverse=True)


def synthetic_market(n=900, k=8, seed=1):
    rng = np.random.default_rng(seed)
    spy = 300 * np.cumprod(1 + 0.0004 + rng.normal(0, 0.009, n))
    bars = {}
    for i in range(k):
        drift = 0.0002 + 0.0006 * (i % 4)
        c = 40 * np.cumprod(1 + drift + rng.normal(0, 0.017, n))
        v = rng.uniform(1.5e6, 4.5e6, n)
        bars[f"S{i}"] = (c, v)
    return spy, bars


def test_backtest_runs_end_to_end_with_costs(cfg, bars_factory):
    spy_c, raw = synthetic_market()
    spy = bars_factory(spy_c, volume=50_000_000)
    bars = {s: bars_factory(c, volume=v) for s, (c, v) in raw.items()}
    start, end = str(spy.index[260].date()), str(spy.index[-1].date())
    r0 = run_backtest(bars, spy, cfg, start, end, cost_bps=0)
    r1 = run_backtest(bars, spy, cfg, start, end, cost_bps=25)
    m = r1.metrics()
    assert m["trades"]["count"] > 0
    assert set(r1.trades["exit_reason"]) <= {"stop", "stop (gap)", "trailing stop", "target", "time limit", "end of test"}
    assert r1.equity.iloc[-1] < r0.equity.iloc[-1]          # costs must hurt
    assert m["benchmark_buy_and_hold"]["total_return_pct"] == pytest.approx(
        (spy_c[-1] / spy.loc[start, "close"] - 1) * 100, abs=0.05)
    # Never more open positions than allowed, never negative cash -> equity stays positive
    assert (r1.equity > 0).all()


def test_journal_roundtrip(tmp_path, cfg):
    from datetime import date
    from agent.models import AccountState, TradePlan
    from agent.risk import evaluate

    j = Journal(tmp_path / "j.sqlite")
    run = j.start_run("scan", "dry_run", cfg.settings["version"])
    p = TradePlan("AAA", "pullback", date(2026, 1, 5), 99, 100, 95, 115)
    d = evaluate(p, AccountState(50, 50, 50, 50), cfg)
    pid = j.add_plan(run, d)
    j.record_human_decision(pid, "watchlist", "wait for a better entry")
    with pytest.raises(ValueError):
        j.record_human_decision(pid, "maybe")
    row = j.db.execute("SELECT human_decision FROM plans WHERE id=?", (pid,)).fetchone()
    assert row[0] == "watchlist"


def test_stop_clamped_to_atr_band(cfg):
    from agent.planner import stop_level
    p = cfg.settings["planner"]
    # support far below: stop pulled up to max_stop_atr
    s, basis = stop_level(100.0, 80.0, 2.0, p)
    assert s == 100.0 - p["max_stop_atr"] * 2.0 and "too far" in basis
    # support right under entry: stop pushed down to min_stop_atr
    s, basis = stop_level(100.0, 99.9, 2.0, p)
    assert s == 100.0 - p["min_stop_atr"] * 2.0 and "too close" in basis
    # support in the band: structural stop kept
    s, basis = stop_level(100.0, 97.0, 2.0, p)
    assert abs(s - 97.0 * (1 - p["stop_buffer_pct"] / 100)) < 1e-9 and basis == "support"


def test_blue_sky_target_meets_min_reward_risk(cfg, bars_factory):
    import numpy as np
    closes = np.linspace(50, 150, 300)          # steady new highs, no resistance
    a = annotate(bars_factory(closes), cfg)
    from agent.models import Signal
    sig = Signal("AAA", "momentum", a.index[-1].date(), float(a["close"].iloc[-1]), 1.0,
                 float(a["low"].iloc[-21:-1].min()))
    p = make_plan(sig, a, cfg)
    assert p.reward_risk() >= cfg.limit("trade.min_reward_risk")
    assert "no resistance" in p.invalidation


def test_only_enabled_setups_become_signals(cfg, bars_factory):
    from agent.screener import enabled_setups
    assert enabled_setups(cfg) == ("breakout",)
    closes, vol = trend_with_breakout()
    a = annotate(bars_factory(closes, volume=vol), cfg)
    sigs = signals_on(a, "AAA", a.index[-1], enabled_setups(cfg))
    assert sigs and all(s.setup == "breakout" for s in sigs)
