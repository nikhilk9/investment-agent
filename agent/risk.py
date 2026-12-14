"""Risk manager: hard checks with veto power, and position sizing.

Every rule reads config/limits.yaml. A plan is approved only if every check
passes; the reasons list says exactly which checks failed.
"""
from __future__ import annotations

from typing import Optional

from .config import Config
from .models import AccountState, Decision, TradePlan


def circuit_breakers(account: AccountState, cfg: Config) -> list[str]:
    """Account-level reasons to block ALL new buys."""
    reasons = []
    if account.day_pnl_pct <= -cfg.limit("circuit_breakers.daily_loss_halt_pct"):
        reasons.append(
            f"daily loss {account.day_pnl_pct:.1f}% hit the "
            f"-{cfg.limit('circuit_breakers.daily_loss_halt_pct')}% limit"
        )
    if account.drawdown_pct >= cfg.limit("circuit_breakers.drawdown_halt_pct"):
        reasons.append(
            f"drawdown {account.drawdown_pct:.1f}% hit the "
            f"{cfg.limit('circuit_breakers.drawdown_halt_pct')}% halt; needs Nikhil's review"
        )
    if account.buys_today >= cfg.limit("portfolio.max_new_buys_per_day"):
        reasons.append("already made the maximum new buys today")
    if len(account.positions) >= cfg.limit("portfolio.max_open_positions"):
        reasons.append("already at the maximum number of open positions")
    return reasons


def evaluate(
    plan: TradePlan,
    account: AccountState,
    cfg: Config,
    days_to_earnings: Optional[int] = None,
) -> Decision:
    reasons: list[str] = list(circuit_breakers(account, cfg))
    entry = plan.entry_high  # size and judge against the worst fill in the zone

    if cfg.limit("trade.require_written_plan") and not (plan.stop > 0 and plan.target > 0):
        reasons.append("no complete written plan")
    if plan.stop >= entry:
        reasons.append("stop is not below entry")
    if any(p.symbol == plan.symbol for p in account.positions):
        reasons.append("already holding this symbol")
    if entry < cfg.limit("filters.min_price"):
        reasons.append(f"price below ${cfg.limit('filters.min_price')}")

    rr = plan.reward_risk(entry)
    if rr < cfg.limit("trade.min_reward_risk"):
        reasons.append(f"reward:risk {rr:.2f} is below {cfg.limit('trade.min_reward_risk')}")

    stop_pct = plan.stop_distance_pct(entry)
    if stop_pct > cfg.limit("trade.max_stop_distance_pct"):
        reasons.append(f"stop is {stop_pct:.1f}% away, over {cfg.limit('trade.max_stop_distance_pct')}%")

    blackout = cfg.limit("filters.earnings_blackout_days")
    if days_to_earnings is not None and 0 <= days_to_earnings <= blackout:
        reasons.append(f"earnings in {days_to_earnings} trading days")

    # Sizing
    notional, risk_dollars = size_position(plan, account, cfg)
    if notional < cfg.limit("execution.min_order_notional"):
        reasons.append(f"position size ${notional:.2f} is below the ${cfg.limit('execution.min_order_notional')} minimum")

    approved = not reasons
    return Decision(
        plan=plan,
        approved=approved,
        reasons=reasons or ["all checks passed"],
        notional=round(notional, 2) if approved else 0.0,
        qty_estimate=round(notional / entry, 6) if approved and entry > 0 else 0.0,
        risk_dollars=round(risk_dollars, 2) if approved else 0.0,
    )


def size_position(plan: TradePlan, account: AccountState, cfg: Config) -> tuple[float, float]:
    """Return (dollar notional, dollars at risk) for a plan.

    The smallest of: the 2% risk-per-trade size, the 25% position cap,
    remaining total-open-risk budget, and settled cash.
    """
    entry = plan.entry_high
    risk_per_share = entry - plan.stop
    if risk_per_share <= 0 or account.equity <= 0:
        return 0.0, 0.0
    risk_fraction = risk_per_share / entry

    max_risk = account.equity * cfg.limit("trade.max_loss_per_trade_pct") / 100.0
    total_budget = account.equity * cfg.limit("portfolio.max_total_open_risk_pct") / 100.0
    remaining_budget = max(0.0, total_budget - account.total_open_risk)
    allowed_risk = min(max_risk, remaining_budget)

    by_risk = allowed_risk / risk_fraction
    by_cap = account.equity * cfg.limit("portfolio.max_position_pct") / 100.0
    # limits.yaml forbids spending unsettled cash, so only settled cash counts.
    cash = account.settled_cash
    notional = max(0.0, min(by_risk, by_cap, cash))
    return notional, notional * risk_fraction
