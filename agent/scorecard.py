"""Pilot scorecard: is the agent beating the index fund it has to justify itself against?

Pure functions only, so the gate logic is testable without a broker or database.
The rules live in config/limits.yaml under `pilot_gate` (Nikhil's decisions,
16 and 18 Dec 2026): the agent earns real money only if its shadow trades
(every qualifying signal, see agent/shadow.py) show a positive average result
over enough trades, AND the real book, after costs, beats the benchmark with a
max drawdown no worse than the benchmark's.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional, Sequence


@dataclass(frozen=True)
class Point:
    day: date
    equity: float
    benchmark: float


@dataclass(frozen=True)
class ClosedTrade:
    entry_price: float
    exit_price: float
    qty: float
    pnl: float


@dataclass(frozen=True)
class Gate:
    benchmark: str
    start: str
    check_in_real_trades: int
    min_shadow_trades: int
    max_days: int
    cost_bps_per_side: float


@dataclass(frozen=True)
class Scorecard:
    start: Optional[date]
    end: Optional[date]
    days: int
    agent_return_pct: float
    benchmark_return_pct: float
    agent_max_dd_pct: float
    benchmark_max_dd_pct: float
    closed_trades: int
    win_rate_pct: Optional[float]
    est_costs: float
    status: str          # in_progress | pass | fail
    reasons: tuple[str, ...]
    shadow_closed: int = 0
    shadow_avg_r: Optional[float] = None
    check_in_due: bool = False


def max_drawdown_pct(values: Sequence[float]) -> float:
    """Largest peak-to-trough fall, as a positive percentage."""
    peak, worst = float("-inf"), 0.0
    for v in values:
        peak = max(peak, v)
        if peak > 0:
            worst = max(worst, (peak - v) / peak * 100.0)
    return worst


def estimated_costs(trades: Sequence[ClosedTrade], cost_bps_per_side: float) -> float:
    rate = cost_bps_per_side / 10_000.0
    return sum((t.entry_price + t.exit_price) * t.qty * rate for t in trades)


def score(points: Sequence[Point], trades: Sequence[ClosedTrade], gate: Gate,
          shadow_r: Sequence[float] = ()) -> Scorecard:
    """`shadow_r`: R results of the closed shadow trades taken under the live market filter."""
    pts = sorted((p for p in points if p.benchmark and p.equity), key=lambda p: p.day)
    n = len(trades)
    costs = estimated_costs(trades, gate.cost_bps_per_side)
    wins = sum(1 for t in trades if t.pnl > 0)
    win_rate = wins / n * 100.0 if n else None
    sn = len(shadow_r)
    savg = sum(shadow_r) / sn if sn else None
    check_in = n >= gate.check_in_real_trades
    extra = dict(shadow_closed=sn, shadow_avg_r=savg, check_in_due=check_in)
    if len(pts) < 2:
        return Scorecard(pts[0].day if pts else None, pts[-1].day if pts else None, 0,
                         0.0, 0.0, 0.0, 0.0, n, win_rate, costs, "in_progress",
                         ("not enough daily snapshots yet",), **extra)

    first, last = pts[0], pts[-1]
    days = (last.day - first.day).days
    # Costs are taken off the final equity only; drawdown uses raw equity.
    agent_ret = ((last.equity - costs) / first.equity - 1) * 100.0
    bench_ret = (last.benchmark / first.benchmark - 1) * 100.0
    agent_dd = max_drawdown_pct([p.equity for p in pts])
    bench_dd = max_drawdown_pct([p.benchmark for p in pts])

    done = sn >= gate.min_shadow_trades or days >= gate.max_days
    if not done:
        notes = [f"{sn}/{gate.min_shadow_trades} shadow trades closed, day {days}/{gate.max_days}"]
        if check_in:
            notes.append(f"check-in due: {n} real trades closed (review that orders, stops and "
                         f"records work; not a verdict)")
        return Scorecard(first.day, last.day, days, agent_ret, bench_ret, agent_dd, bench_dd,
                         n, win_rate, costs, "in_progress", tuple(notes), **extra)

    reasons = []
    if sn < gate.min_shadow_trades:
        reasons.append(f"only {sn} shadow trades closed in {days} days (need {gate.min_shadow_trades}); too few to judge")
    if savg is not None and savg <= 0:
        reasons.append(f"shadow trades averaged {savg:+.2f}R; no sign of an edge")
    if agent_ret <= bench_ret:
        reasons.append(f"return after costs {agent_ret:+.2f}% did not beat {gate.benchmark} {bench_ret:+.2f}%")
    if agent_dd > bench_dd:
        reasons.append(f"max drawdown {agent_dd:.2f}% worse than {gate.benchmark} {bench_dd:.2f}%")
    status = "fail" if reasons else "pass"
    if not reasons:
        reasons.append(f"beat {gate.benchmark} by {agent_ret - bench_ret:.2f} points with a smaller drawdown; "
                       f"shadow trades averaged {savg:+.2f}R over {sn}")
    return Scorecard(first.day, last.day, days, agent_ret, bench_ret, agent_dd, bench_dd,
                     n, win_rate, costs, status, tuple(reasons), **extra)
