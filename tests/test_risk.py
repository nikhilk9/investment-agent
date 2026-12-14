from datetime import date

import pytest

from agent.models import AccountState, Position, TradePlan
from agent.risk import evaluate, size_position


def plan(entry=100.0, stop=95.0, target=115.0, symbol="AAA"):
    return TradePlan(symbol, "breakout", date(2026, 1, 5), entry_low=entry * 0.99,
                     entry_high=entry, stop=stop, target=target)


def account(equity=50.0, cash=50.0, positions=None, peak=None, sod=None, buys=0):
    return AccountState(equity=equity, settled_cash=cash, peak_equity=peak or equity,
                        start_of_day_equity=sod or equity, positions=positions or [], buys_today=buys)


def test_good_plan_passes_and_is_sized(cfg):
    d = evaluate(plan(), account(), cfg)
    assert d.approved, d.reasons
    # 2% of $50 = $1 risk; 5% stop -> $20 by risk; 25% cap -> $12.50 wins
    assert d.notional == pytest.approx(12.5)
    assert d.risk_dollars == pytest.approx(0.625, abs=0.01)


def test_reward_risk_below_two_blocked(cfg):
    d = evaluate(plan(target=109.0), account(), cfg)
    assert not d.approved
    assert any("reward:risk" in r for r in d.reasons)


def test_stop_too_wide_blocked(cfg):
    d = evaluate(plan(stop=90.0, target=130.0), account(), cfg)
    assert not d.approved
    assert any("away" in r for r in d.reasons)


def test_stop_above_entry_blocked(cfg):
    d = evaluate(plan(stop=101.0), account(), cfg)
    assert not d.approved


def test_max_positions_blocked(cfg):
    pos = [Position(f"S{i}", 0.1, 100, 95) for i in range(4)]
    d = evaluate(plan(), account(positions=pos), cfg)
    assert not d.approved
    assert any("maximum number of open positions" in r for r in d.reasons)


def test_max_buys_per_day_blocked(cfg):
    d = evaluate(plan(), account(buys=2), cfg)
    assert not d.approved


def test_daily_loss_halt(cfg):
    d = evaluate(plan(), account(equity=47.0, sod=50.0), cfg)  # -6%
    assert not d.approved
    assert any("daily loss" in r for r in d.reasons)


def test_drawdown_halt(cfg):
    d = evaluate(plan(), account(equity=42.0, peak=50.0, sod=42.0), cfg)  # -16%
    assert not d.approved
    assert any("drawdown" in r for r in d.reasons)


def test_already_holding_blocked(cfg):
    d = evaluate(plan(), account(positions=[Position("AAA", 0.1, 100, 95)]), cfg)
    assert not d.approved


def test_earnings_blackout(cfg):
    d = evaluate(plan(), account(), cfg, days_to_earnings=1)
    assert not d.approved
    assert evaluate(plan(), account(), cfg, days_to_earnings=10).approved


def test_total_open_risk_budget_shrinks_size(cfg):
    # 6% of $50 = $3 budget; existing positions already risk $2.50 -> $0.50 left
    pos = [Position("X", 1.0, 10.0, 8.75), Position("Y", 1.0, 10.0, 8.75)]  # $1.25 each
    notional, risk = size_position(plan(), account(positions=pos), cfg)
    assert risk == pytest.approx(0.5)
    assert notional == pytest.approx(10.0)


def test_settled_cash_caps_size(cfg):
    notional, _ = size_position(plan(), account(cash=4.0), cfg)
    assert notional == pytest.approx(4.0)


def test_below_minimum_order_blocked(cfg):
    d = evaluate(plan(), account(cash=0.5), cfg)
    assert not d.approved
    assert any("minimum" in r for r in d.reasons)
