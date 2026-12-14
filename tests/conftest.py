import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.config import load_config  # noqa: E402


@pytest.fixture
def cfg():
    return load_config()


def make_bars(closes, volume=2_000_000, start="2020-01-01", spread=0.01):
    closes = np.asarray(closes, dtype=float)
    idx = pd.bdate_range(start, periods=len(closes))
    opens = np.concatenate([[closes[0]], closes[:-1]])
    high = np.maximum(opens, closes) * (1 + spread)
    low = np.minimum(opens, closes) * (1 - spread)
    vol = np.full(len(closes), float(volume)) if np.isscalar(volume) else np.asarray(volume, float)
    return pd.DataFrame({"open": opens, "high": high, "low": low, "close": closes, "volume": vol}, index=idx)


@pytest.fixture
def bars_factory():
    return make_bars
