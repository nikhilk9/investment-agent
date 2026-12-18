"""Backtester: replays the screener, planner, risk manager and exit rules on
past daily bars, with trading costs, and compares against buying and holding
the benchmark (SPY) over the same days.

Rules of the replay (kept deliberately conservative):
  * Signals use data up to day t's close; entries happen at day t+1's open,
    only if that open is inside the plan's entry zone and above the stop.
  * A stop is hit if the day's low touches it; if the day OPENS below the
    stop we assume the fill at the open (gap risk is real).
  * At the target, sell `partial_take_profit_fraction`, move the stop to
    breakeven, then trail the stop at close - trail_atr_mult * ATR.
  * After `max_hold_days_before_review` sessions the position is closed at
    the close (in live trading this is a review, here we exit to stay honest).
  * Costs: `cost_bps` per side on every fill (spread + slippage + fees).
  * The 15% drawdown halt needs a human in live trading; here we RECORD the
    dates it would have fired but keep trading, so the full history is seen.

Known limits: the universe list is today's large caps (survivorship bias,
which flatters results), and settlement timing is ignored.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import indicators as ind
from .config import Config
from .models import AccountState, Position, Signal
from .planner import make_plan
from .risk import evaluate
from .screener import annotate, enabled_setups


@dataclass
class BTPosition:
    symbol: str
    setup: str
    qty: float
    entry: float
    stop: float
    target: float
    initial_risk: float           # dollars at risk at entry
    opened_i: int
    partial_done: bool = False
    realized: float = 0.0         # proceeds from partial sells
    sold_qty: float = 0.0
    cost_basis: float = 0.0


@dataclass
class BTResult:
    equity: pd.Series
    benchmark: pd.Series
    trades: pd.DataFrame
    halt_dates: list = field(default_factory=list)

    def metrics(self) -> dict:
        return {
            "strategy": _perf(self.equity),
            "benchmark_buy_and_hold": _perf(self.benchmark),
            "trades": _trade_stats(self.trades),
            "drawdown_halt_would_fire_on": [str(d.date()) for d in self.halt_dates[:5]],
        }


def _perf(series: pd.Series) -> dict:
    series = series.dropna()
    if len(series) < 2:
        return {}
    total = series.iloc[-1] / series.iloc[0] - 1
    years = (series.index[-1] - series.index[0]).days / 365.25
    cagr = (1 + total) ** (1 / years) - 1 if years > 0 else np.nan
    peak = series.cummax()
    max_dd = ((series - peak) / peak).min()
    daily = series.pct_change().dropna()
    sharpe = daily.mean() / daily.std() * np.sqrt(252) if daily.std() > 0 else np.nan
    return {
        "total_return_pct": round(total * 100, 2),
        "cagr_pct": round(cagr * 100, 2),
        "max_drawdown_pct": round(max_dd * 100, 2),
        "sharpe": round(float(sharpe), 2),
    }


def _trade_stats(trades: pd.DataFrame) -> dict:
    if trades.empty:
        return {"count": 0}
    wins = trades[trades["pnl"] > 0]
    losses = trades[trades["pnl"] <= 0]
    avg_win = wins["pnl"].mean() if len(wins) else 0.0
    avg_loss = -losses["pnl"].mean() if len(losses) else 0.0
    by_setup = (
        trades.groupby("setup")
        .agg(count=("pnl", "size"), win_rate=("pnl", lambda s: round((s > 0).mean() * 100, 1)),
             avg_r=("r_multiple", lambda s: round(s.mean(), 2)))
        .to_dict(orient="index")
    )
    return {
        "count": int(len(trades)),
        "win_rate_pct": round(len(wins) / len(trades) * 100, 1),
        "avg_win_to_avg_loss": round(avg_win / avg_loss, 2) if avg_loss > 0 else None,
        "avg_r_multiple": round(trades["r_multiple"].mean(), 2),
        "avg_hold_days": round(trades["hold_days"].mean(), 1),
        "by_setup": by_setup,
    }


def run_backtest(
    bars: dict[str, pd.DataFrame],
    benchmark: pd.DataFrame,
    cfg: Config,
    start: str,
    end: str,
    initial_equity: float = 10_000.0,
    cost_bps: float = 5.0,
    regime_series: pd.Series | None = None,
) -> BTResult:
    ind.check_bars(benchmark)
    bench = benchmark.copy()
    bench["sma200"] = ind.sma(bench["close"], cfg.setting("regime.trend_ma_days"))
    dates = bench.loc[start:end].index
    if len(dates) < 2:
        raise ValueError("backtest window has fewer than 2 benchmark days")

    ann: dict[str, pd.DataFrame] = {}
    for sym, df in bars.items():
        a = annotate(df, cfg)
        ann[sym] = a.reindex(a.index.union(dates)).loc[: dates[-1]]

    cost = cost_bps / 10_000.0
    ex = cfg.settings["exits"]
    max_new = cfg.limit("portfolio.max_new_buys_per_day")
    setups = enabled_setups(cfg)

    cash = initial_equity
    positions: dict[str, BTPosition] = {}
    pending: list = []                      # (decision) to try at next open
    equity_curve = []
    trades = []
    halt_dates = []
    peak = initial_equity
    prev_equity = initial_equity

    def close_out(pos: BTPosition, price: float, i: int, reason: str):
        nonlocal cash
        remaining = pos.qty - pos.sold_qty
        proceeds = remaining * price * (1 - cost)
        cash += proceeds
        total_proceeds = pos.realized + proceeds
        pnl = total_proceeds - pos.cost_basis
        trades.append({
            "symbol": pos.symbol, "setup": pos.setup,
            "opened": dates[pos.opened_i], "closed": dates[i],
            "hold_days": i - pos.opened_i, "pnl": pnl,
            "r_multiple": pnl / pos.initial_risk if pos.initial_risk > 0 else 0.0,
            "exit_reason": reason,
        })

    for i, d in enumerate(dates):
        # 1. Manage open positions on today's bar
        for sym in list(positions):
            pos = positions[sym]
            bar = ann[sym].loc[d]
            if pd.isna(bar["open"]):
                continue
            if bar["open"] <= pos.stop:
                close_out(pos, bar["open"], i, "stop (gap)")
                del positions[sym]
                continue
            if bar["low"] <= pos.stop:
                close_out(pos, pos.stop, i, "stop" if not pos.partial_done else "trailing stop")
                del positions[sym]
                continue
            if not pos.partial_done and bar["high"] >= pos.target:
                frac = ex["partial_take_profit_fraction"]
                sell_qty = (pos.qty - pos.sold_qty) * frac
                if frac >= 1.0:
                    close_out(pos, pos.target, i, "target")
                    del positions[sym]
                    continue
                proceeds = sell_qty * pos.target * (1 - cost)
                cash += proceeds
                pos.realized += proceeds
                pos.sold_qty += sell_qty
                pos.partial_done = True
                pos.stop = max(pos.stop, pos.entry)
            if pos.partial_done and not pd.isna(bar["atr14"]):
                pos.stop = max(pos.stop, bar["close"] - ex["trail_atr_mult"] * bar["atr14"])
            if i - pos.opened_i >= ex["max_hold_days_before_review"]:
                close_out(pos, bar["close"], i, "time limit")
                del positions[sym]

        # 2. Fill yesterday's approved plans at today's open
        for dec in pending:
            plan = dec.plan
            if plan.symbol in positions:
                continue
            bar = ann[plan.symbol].loc[d]
            o = bar["open"]
            if pd.isna(o) or not (plan.stop < o <= plan.entry_high):
                continue
            fill = o * (1 + cost)
            notional = min(dec.notional, cash)
            if notional < 1.0:
                continue
            qty = notional / fill
            cash -= notional
            positions[plan.symbol] = BTPosition(
                symbol=plan.symbol, setup=plan.setup, qty=qty, entry=fill,
                stop=plan.stop, target=plan.target,
                initial_risk=max(1e-9, (fill - plan.stop) * qty),
                opened_i=i, cost_basis=notional,
            )
        pending = []

        # 3. Mark to market
        equity = cash + sum(
            (p.qty - p.sold_qty) * _last_close(ann[s], d) for s, p in positions.items()
        )
        equity_curve.append(equity)
        peak = max(peak, equity)
        if (peak - equity) / peak * 100 >= cfg.limit("circuit_breakers.drawdown_halt_pct"):
            halt_dates.append(d)

        # 4. Scan at the close for tomorrow
        b = bench.loc[d]
        # regime_series (optional): a True/False series by date that replaces
        # the default "benchmark above its trend average" market filter.
        if regime_series is None:
            regime_ok = not pd.isna(b["sma200"]) and b["close"] > b["sma200"]
        else:
            regime_ok = bool(regime_series.get(d, False))
        if not regime_ok:
            prev_equity = equity
            continue
        best: dict[str, Signal] = {}
        for sym, a in ann.items():
            row = a.loc[d]
            if pd.isna(row["close"]) or pd.isna(row["sma200"]) or pd.isna(row["rs_score"]):
                continue
            if row["close"] < cfg.limit("filters.min_price"):
                continue
            if pd.isna(row["dollar_vol20"]) or row["dollar_vol20"] < cfg.setting("universe.min_avg_dollar_volume"):
                continue
            for name in setups:
                flag = row[f"sig_{name}"]
                if pd.isna(flag) or not bool(flag):
                    continue
                sup = row[f"sup_{name}"]
                if pd.isna(sup) or sup <= 0 or sup >= row["close"]:
                    continue
                sig = Signal(sym, name, d.date(), float(row["close"]), float(row["rs_score"]), float(sup))
                if sym not in best or sig.score > best[sym].score:
                    best[sym] = sig
        ranked = sorted(best.values(), key=lambda s: s.score, reverse=True)[: cfg.setting("screener.top_n")]

        account = AccountState(
            equity=equity, settled_cash=cash,
            peak_equity=equity,                 # halt recorded above, not enforced (see docstring)
            start_of_day_equity=prev_equity,
            positions=[Position(s, p.qty - p.sold_qty, p.entry, p.stop) for s, p in positions.items()],
        )
        for sig in ranked:
            if len(pending) >= max_new:
                break
            plan = make_plan(sig, ann[sig.symbol].dropna(subset=["close"]), cfg)
            dec = evaluate(plan, account, cfg)
            if dec.approved:
                pending.append(dec)
                account.buys_today += 1
                account.positions.append(Position(plan.symbol, dec.qty_estimate, plan.entry_high, plan.stop))
                account.settled_cash -= dec.notional
        prev_equity = equity

    # Close anything still open at the last close
    last_i = len(dates) - 1
    for sym, pos in list(positions.items()):
        close_out(pos, _last_close(ann[sym], dates[-1]), last_i, "end of test")

    eq = pd.Series(equity_curve, index=dates, name="strategy")
    bm = bench.loc[dates, "close"]
    bm = bm / bm.iloc[0] * initial_equity
    return BTResult(equity=eq, benchmark=bm.rename("benchmark"), trades=pd.DataFrame(trades), halt_dates=halt_dates)


def _last_close(a: pd.DataFrame, d) -> float:
    c = a["close"].loc[:d].dropna()
    return float(c.iloc[-1]) if len(c) else 0.0
