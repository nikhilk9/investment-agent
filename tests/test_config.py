import pytest

from agent.config import ConfigError


def test_loads_and_limits_are_strict(cfg):
    assert cfg.limit("account.cash_only") is True
    assert cfg.limit("trade.min_reward_risk") == 2.0
    assert cfg.limit("portfolio.max_total_open_risk_pct") == 6.0


def test_change_inside_range_bumps_version(cfg):
    new = cfg.with_setting_changes({"exits.trail_atr_mult": 3.0})
    assert new.setting("exits.trail_atr_mult") == 3.0
    assert new.settings["version"] == cfg.settings["version"] + 1
    assert cfg.setting("exits.trail_atr_mult") == 2.5  # original untouched


def test_change_outside_range_refused(cfg):
    with pytest.raises(ConfigError):
        cfg.with_setting_changes({"exits.trail_atr_mult": 9.0})


def test_hard_limits_cannot_be_tuned(cfg):
    with pytest.raises(ConfigError):
        cfg.with_setting_changes({"trade.min_reward_risk": 1.0})
    with pytest.raises(ConfigError):
        cfg.with_setting_changes({"universe.min_avg_dollar_volume": 1})
