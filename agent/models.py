"""Plain data objects passed between modules."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Optional


@dataclass
class Signal:
    symbol: str
    setup: str            # breakout | pullback | momentum | trend_continuation
    asof: date
    price: float
    score: float          # higher is better, comparable across setups
    support: float        # level the setup relies on (stop goes below it)
    notes: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["asof"] = self.asof.isoformat()
        return d


@dataclass
class TradePlan:
    symbol: str
    setup: str
    asof: date
    entry_low: float
    entry_high: float
    stop: float
    target: float
    invalidation: str = ""          # written by the Analyst in plain words
    thesis: str = ""                # one line, written by the Analyst
    main_risk: str = ""
    confidence: Optional[int] = None  # 1..5 from the Analyst

    @property
    def entry_mid(self) -> float:
        return (self.entry_low + self.entry_high) / 2.0

    def reward_risk(self, entry: Optional[float] = None) -> float:
        e = self.entry_high if entry is None else entry
        risk = e - self.stop
        if risk <= 0:
            return 0.0
        return (self.target - e) / risk

    def stop_distance_pct(self, entry: Optional[float] = None) -> float:
        e = self.entry_high if entry is None else entry
        return (e - self.stop) / e * 100.0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["asof"] = self.asof.isoformat()
        d["reward_risk"] = round(self.reward_risk(), 2)
        return d


@dataclass
class Position:
    symbol: str
    qty: float
    entry_price: float
    stop: float
    target: float = 0.0
    opened: Optional[date] = None
    setup: str = ""

    @property
    def open_risk(self) -> float:
        """Dollars lost if the stop is hit (never negative)."""
        return max(0.0, (self.entry_price - self.stop) * self.qty)


@dataclass
class AccountState:
    equity: float
    settled_cash: float
    peak_equity: float
    start_of_day_equity: float
    positions: list[Position] = field(default_factory=list)
    buys_today: int = 0

    @property
    def drawdown_pct(self) -> float:
        if self.peak_equity <= 0:
            return 0.0
        return (self.peak_equity - self.equity) / self.peak_equity * 100.0

    @property
    def day_pnl_pct(self) -> float:
        if self.start_of_day_equity <= 0:
            return 0.0
        return (self.equity - self.start_of_day_equity) / self.start_of_day_equity * 100.0

    @property
    def total_open_risk(self) -> float:
        return sum(p.open_risk for p in self.positions)


@dataclass
class Decision:
    """Risk manager output for one plan."""
    plan: TradePlan
    approved: bool
    reasons: list[str]
    notional: float = 0.0
    qty_estimate: float = 0.0
    risk_dollars: float = 0.0
