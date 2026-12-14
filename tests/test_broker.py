from datetime import date

import pytest

from agent import broker as br
from agent.models import AccountState, TradePlan
from agent.risk import evaluate


def test_live_mode_needs_explicit_confirmation(monkeypatch):
    monkeypatch.setenv("AGENT_MODE", "live")
    monkeypatch.delenv("AGENT_LIVE_CONFIRMED", raising=False)
    with pytest.raises(br.LiveTradingNotConfirmed):
        br.mode()


def test_unknown_mode_refused(monkeypatch):
    monkeypatch.setenv("AGENT_MODE", "yolo")
    with pytest.raises(ValueError):
        br.mode()


def test_dry_run_checks_drift_and_zone(monkeypatch, cfg):
    monkeypatch.setenv("AGENT_MODE", "dry_run")
    b = br.Broker(cfg)
    p = TradePlan("AAA", "breakout", date(2026, 1, 5), 99.0, 100.0, 95.0, 115.0)
    d = evaluate(p, AccountState(50, 50, 50, 50), cfg)
    assert b.buy(d, 99.5).status == "dry_run"
    assert b.buy(d, 103.0).status == "cancelled"     # drift > 2%
    assert b.buy(d, 100.6).status == "cancelled"     # above entry zone


def test_unapproved_decision_refused(monkeypatch, cfg):
    monkeypatch.setenv("AGENT_MODE", "dry_run")
    b = br.Broker(cfg)
    p = TradePlan("AAA", "breakout", date(2026, 1, 5), 99.0, 100.0, 95.0, 104.0)  # R:R < 2
    d = evaluate(p, AccountState(50, 50, 50, 50), cfg)
    assert b.buy(d, 99.5).status == "refused"


def test_autopilot_refuses_outside_paper(monkeypatch):
    import scripts.auto as auto
    monkeypatch.setenv("AGENT_MODE", "dry_run")
    assert auto.main() == 1
