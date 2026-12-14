# Investment agent (swing-trading pilot)

Design: https://claude.ai/artifact/Bb5DLD4HKPo2mWu3SVb2mn

A daily swing-trading agent for liquid US stocks. Rules do the numbers,
Claude does the reading, Nikhil approves every trade during the pilot.

## Layout

| Path | What |
| --- | --- |
| `config/limits.yaml` | Hard safety limits. Only Nikhil changes these. |
| `config/settings.yaml` | Tunable settings (versioned). |
| `config/ranges.yaml` | The only ranges the learning loop may move settings within. |
| `config/universe.txt` | Tradeable symbols (reviewed quarterly). |
| `agent/screener.py` | Breakout, pullback, momentum, trend continuation. |
| `agent/planner.py` | Entry zone, stop, target for each signal. |
| `agent/risk.py` | Every hard check plus position sizing. |
| `agent/broker.py` | The only code that talks to Alpaca trading. |
| `agent/backtest.py` | Replays the rules on past data with costs vs SPY. |
| `agent/journal.py` | SQLite record of every decision and outcome. |
| `prompts/analyst.md` | Instructions for the Claude Analyst step. |
| `scripts/scan.py` | Morning scan: writes `out/plans-<date>.json`. |
| `scripts/backtest.py` | Backtest with tuning and out-of-sample windows. |
| `scripts/manage.py` | Daily stops, equity snapshot, exits needing approval. |
| `scripts/place.py` | Records the approval and places the buy. |
| `scripts/sell.py` | Approved partial or full exit. |
| `agent/book.py` | The agent's own $50 book, rebuilt from its tagged Alpaca orders. |

## Environment

- `ALPACA_API_KEY_ID`, `ALPACA_API_SECRET_KEY`: paper keys (never commit).
- `AGENT_MODE`: `dry_run` (default), `paper`, or `live`.
- `AGENT_LIVE_CONFIRMED=yes`: required in addition for `live`.
- `AGENT_STATE_DIR`: where plans and the journal live (scheduled runs use `/mnt/project-files/investment-agent-state/`).
- `ALPACA_DATA_FEED`: `sip` (default; free for data older than 15 min) or `iex` (history only from late 2018, partial volume).

## Tests

    pip install -r requirements.txt
    python -m pytest -q

Pilot routine: see `docs/results/2026-12-14-paper-pilot-setup.md`.
