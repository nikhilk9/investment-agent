"""Journal: a SQLite record of every run, plan, decision, order and outcome.

The weekly review reads only from here, so anything the agent learns from
must be written here first.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_utc TEXT NOT NULL,
    kind TEXT NOT NULL,              -- scan | execute | midday | close | review | backtest
    mode TEXT NOT NULL,              -- paper | live | dry_run | backtest
    settings_version INTEGER NOT NULL,
    notes TEXT
);
CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    symbol TEXT NOT NULL,
    setup TEXT NOT NULL,
    plan_json TEXT NOT NULL,
    approved_by_risk INTEGER NOT NULL,
    risk_reasons TEXT NOT NULL,
    notional REAL,
    human_decision TEXT,             -- approve | watchlist | reject | no_reply
    human_note TEXT
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER REFERENCES plans(id),
    created_utc TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    notional REAL,
    qty REAL,
    broker_order_id TEXT,
    status TEXT NOT NULL,
    reason TEXT
);
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id INTEGER REFERENCES plans(id),
    symbol TEXT NOT NULL,
    setup TEXT NOT NULL,
    opened TEXT NOT NULL,
    closed TEXT,
    entry_price REAL NOT NULL,
    exit_price REAL,
    qty REAL NOT NULL,
    pnl REAL,
    r_multiple REAL,
    exit_reason TEXT,
    confidence INTEGER,
    mode TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS snapshots (
    day TEXT PRIMARY KEY,
    equity REAL NOT NULL,
    cash REAL NOT NULL,
    benchmark_close REAL,
    mode TEXT NOT NULL,
    benchmark_symbol TEXT            -- NULL on rows written before 16 Dec 2026 (those held SPY)
);
CREATE TABLE IF NOT EXISTS settings_versions (
    version INTEGER PRIMARY KEY,
    created_utc TEXT NOT NULL,
    settings_json TEXT NOT NULL,
    changed_keys TEXT,
    approved_by TEXT,
    evidence TEXT
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Journal:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(snapshots)")}
        if "benchmark_symbol" not in cols:
            self.db.execute("ALTER TABLE snapshots ADD COLUMN benchmark_symbol TEXT")
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    def start_run(self, kind: str, mode: str, settings_version: int, notes: str = "") -> int:
        cur = self.db.execute(
            "INSERT INTO runs (started_utc, kind, mode, settings_version, notes) VALUES (?,?,?,?,?)",
            (_now(), kind, mode, settings_version, notes),
        )
        self.db.commit()
        return int(cur.lastrowid)

    def add_plan(self, run_id: int, decision) -> int:
        plan = decision.plan
        cur = self.db.execute(
            "INSERT INTO plans (run_id, symbol, setup, plan_json, approved_by_risk, risk_reasons, notional)"
            " VALUES (?,?,?,?,?,?,?)",
            (
                run_id,
                plan.symbol,
                plan.setup,
                json.dumps(plan.to_dict()),
                int(decision.approved),
                json.dumps(decision.reasons),
                decision.notional,
            ),
        )
        self.db.commit()
        return int(cur.lastrowid)

    def record_human_decision(self, plan_id: int, decision: str, note: str = "") -> None:
        if decision not in ("approve", "watchlist", "reject", "no_reply"):
            raise ValueError(f"unknown decision {decision!r}")
        self.db.execute(
            "UPDATE plans SET human_decision=?, human_note=? WHERE id=?", (decision, note, plan_id)
        )
        self.db.commit()

    def add_order(self, plan_id: Optional[int], symbol: str, side: str, status: str,
                  notional: Optional[float] = None, qty: Optional[float] = None,
                  broker_order_id: Optional[str] = None, reason: str = "") -> int:
        cur = self.db.execute(
            "INSERT INTO orders (plan_id, created_utc, symbol, side, notional, qty, broker_order_id, status, reason)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (plan_id, _now(), symbol, side, notional, qty, broker_order_id, status, reason),
        )
        self.db.commit()
        return int(cur.lastrowid)

    def add_trade(self, **fields: Any) -> int:
        cols = ",".join(fields)
        marks = ",".join("?" for _ in fields)
        cur = self.db.execute(f"INSERT INTO trades ({cols}) VALUES ({marks})", tuple(fields.values()))
        self.db.commit()
        return int(cur.lastrowid)

    def snapshot(self, day: str, equity: float, cash: float, benchmark_close: Optional[float], mode: str,
                 benchmark_symbol: Optional[str] = None) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO snapshots (day, equity, cash, benchmark_close, mode, benchmark_symbol)"
            " VALUES (?,?,?,?,?,?)",
            (day, equity, cash, benchmark_close, mode, benchmark_symbol),
        )
        self.db.commit()

    def save_settings_version(self, version: int, settings: dict, changed_keys: list[str],
                              approved_by: str, evidence: str) -> None:
        self.db.execute(
            "INSERT INTO settings_versions (version, created_utc, settings_json, changed_keys, approved_by, evidence)"
            " VALUES (?,?,?,?,?,?)",
            (version, _now(), json.dumps(settings), json.dumps(changed_keys), approved_by, evidence),
        )
        self.db.commit()

    def peak_and_last_equity(self, default: float) -> tuple[float, float]:
        row = self.db.execute(
            "SELECT MAX(equity) AS peak, (SELECT equity FROM snapshots ORDER BY day DESC LIMIT 1) AS last"
            " FROM snapshots").fetchone()
        if row is None or row["peak"] is None:
            return default, default
        return float(row["peak"]), float(row["last"])

    def snapshots(self, mode: str, benchmark_symbol: str) -> list[sqlite3.Row]:
        return list(self.db.execute(
            "SELECT * FROM snapshots WHERE mode=? AND benchmark_symbol=? ORDER BY day", (mode, benchmark_symbol)))

    def closed_trades(self, mode: Optional[str] = None) -> list[sqlite3.Row]:
        q = "SELECT * FROM trades WHERE closed IS NOT NULL"
        args: tuple = ()
        if mode:
            q += " AND mode=?"
            args = (mode,)
        return list(self.db.execute(q + " ORDER BY closed", args))
