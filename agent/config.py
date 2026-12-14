"""Load hard limits, tunable settings and their allowed ranges.

Hard limits live in config/limits.yaml and are never changed by code.
Settings live in config/settings.yaml and may only move inside
config/ranges.yaml. Loading fails loudly if a setting is out of range.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"


class ConfigError(ValueError):
    """Raised when configuration is missing, malformed or out of range."""


def _load_yaml(path: Path) -> dict:
    if not path.exists():
        raise ConfigError(f"Missing config file: {path}")
    with path.open() as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ConfigError(f"Config file is not a mapping: {path}")
    return data


def get_path(data: dict, dotted: str) -> Any:
    node: Any = data
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            raise ConfigError(f"Setting not found: {dotted}")
        node = node[part]
    return node


def set_path(data: dict, dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    node = data
    for part in parts[:-1]:
        if part not in node or not isinstance(node[part], dict):
            raise ConfigError(f"Setting not found: {dotted}")
        node = node[part]
    if parts[-1] not in node:
        raise ConfigError(f"Setting not found: {dotted}")
    node[parts[-1]] = value


def validate_ranges(settings: dict, ranges: dict) -> None:
    for dotted, bounds in ranges.items():
        lo, hi = bounds
        value = get_path(settings, dotted)
        if not (lo <= value <= hi):
            raise ConfigError(f"{dotted}={value} is outside allowed range [{lo}, {hi}]")


@dataclass(frozen=True)
class Config:
    limits: dict
    settings: dict
    ranges: dict

    def limit(self, dotted: str) -> Any:
        return get_path(self.limits, dotted)

    def setting(self, dotted: str) -> Any:
        return get_path(self.settings, dotted)

    def with_setting_changes(self, changes: dict[str, Any]) -> "Config":
        """Return a new Config with tunable settings changed.

        Refuses any key that is not listed in ranges.yaml (so hard limits
        and untunable settings can never be changed this way) and any value
        outside its range.
        """
        new_settings = copy.deepcopy(self.settings)
        for dotted, value in changes.items():
            if dotted not in self.ranges:
                raise ConfigError(f"{dotted} is not a tunable setting")
            set_path(new_settings, dotted, value)
        validate_ranges(new_settings, self.ranges)
        new_settings["version"] = int(self.settings.get("version", 0)) + 1
        return Config(self.limits, new_settings, self.ranges)


def load_config(config_dir: Path = CONFIG_DIR) -> Config:
    limits = _load_yaml(config_dir / "limits.yaml")
    settings = _load_yaml(config_dir / "settings.yaml")
    ranges = _load_yaml(config_dir / "ranges.yaml")
    validate_ranges(settings, ranges)
    if limits["account"]["cash_only"] is not True or limits["account"]["allow_short"] is not False:
        raise ConfigError("limits.yaml must keep cash_only=true and allow_short=false")
    return Config(limits=limits, settings=settings, ranges=ranges)
