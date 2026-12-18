from datetime import date, timedelta

from agent.book import OrderFact, build_book, make_tag
from agent.scorecard import ClosedTrade, Gate, Point, max_drawdown_pct, score

GATE = Gate(benchmark="VT", start="2027-01-04", check_in_real_trades=20, min_shadow_trades=100,
            max_days=183, cost_bps_per_side=5.0)
GOOD = [0.5] * 100
D0 = date(2027, 1, 4)


def series(equities, bench):
    return [Point(D0 + timedelta(days=i), e, b) for i, (e, b) in enumerate(zip(equities, bench))]


def trades(n, pnl=1.0):
    return [ClosedTrade(10.0, 10.0 + pnl, 1.0, pnl) for _ in range(n)]


def test_max_drawdown():
    assert max_drawdown_pct([100, 120, 90, 130]) == 25.0
    assert max_drawdown_pct([100, 101, 102]) == 0.0


def test_in_progress_until_enough_shadow_trades_or_days():
    sc = score(series([50, 52], [100, 101]), trades(25), GATE, [0.5] * 99)
    assert sc.status == "in_progress"
    assert sc.check_in_due and any("check-in due" in r for r in sc.reasons)
    assert abs(sc.benchmark_return_pct - 1.0) < 1e-9


def test_pass_needs_higher_return_after_costs_and_smaller_drawdown():
    sc = score(series([50, 49, 60], [100, 95, 105]), trades(20), GATE, GOOD)
    assert sc.status == "pass", sc.reasons


def test_fail_when_below_benchmark():
    sc = score(series([50, 50, 51], [100, 99, 110]), trades(20), GATE, GOOD)
    assert sc.status == "fail"
    assert any("did not beat VT" in r for r in sc.reasons)


def test_fail_when_drawdown_worse_even_if_return_higher():
    sc = score(series([50, 30, 70], [100, 95, 105]), trades(20), GATE, GOOD)
    assert sc.status == "fail"
    assert any("drawdown" in r for r in sc.reasons)


def test_time_up_with_too_few_trades_fails():
    pts = [Point(D0, 50, 100), Point(D0 + timedelta(days=183), 60, 101)]
    sc = score(pts, trades(4), GATE, [0.5] * 40)
    assert sc.status == "fail"
    assert any("too few" in r for r in sc.reasons)


def test_fail_when_shadow_trades_show_no_edge():
    sc = score(series([50, 49, 60], [100, 95, 105]), trades(5), GATE, [-0.1] * 100)
    assert sc.status == "fail"
    assert any("no sign of an edge" in r for r in sc.reasons)


def test_costs_come_off_the_agent_return():
    sc = score(series([50, 50.0], [100, 100]), [ClosedTrade(100.0, 100.0, 1.0, 0.0)], GATE)
    # 5 bps on $100 in and $100 out = $0.10 off $50 = -0.2%
    assert abs(sc.est_costs - 0.10) < 1e-9
    assert abs(sc.agent_return_pct + 0.2) < 1e-9


def test_book_records_closed_positions():
    d = date(2026, 12, 15)
    f = lambda tag, side, q, p, t: OrderFact(tag, side, "filled", q, p, t)  # noqa: E731
    b = build_book([
        f(make_tag("buy", 1, "AMD", 95.0, 110.0, d), "buy", 0.1, 100.0, "2026-12-15T14:31:00"),
        f(make_tag("tp", 1, "AMD", 100.0, 110.0, d), "sell", 0.05, 110.0, "2026-12-17T15:00:00"),
        f(make_tag("stop", 1, "AMD", 100.0, 110.0, d), "sell", 0.05, 100.0, "2026-12-18T15:00:00"),
    ], 50.0)
    assert not b.positions and len(b.closed) == 1
    c = b.closed[0]
    assert (c.symbol, c.closed) == ("AMD", date(2026, 12, 18))
    assert abs(c.entry_price - 100.0) < 1e-9 and abs(c.exit_price - 105.0) < 1e-9
    assert abs(c.pnl - 0.5) < 1e-9
