"""Paper pilot autopilot: act on today's READY plans and exit proposals.

    AGENT_MODE=paper python -m scripts.auto

Only runs in paper mode and only if limits.yaml approval.auto_approve_in_paper
is true (Nikhil's rule for the pilot). Live trading always needs approval.
Every plan still passes the full risk check again inside scripts.place.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.broker import mode  # noqa: E402
from agent.config import load_config  # noqa: E402
from agent.pilot import state_dir, today_utc  # noqa: E402


def main() -> int:
    cfg = load_config()
    if mode() != "paper" or not cfg.limit("approval.auto_approve_in_paper"):
        print("REFUSED: autopilot only runs in paper mode with approval.auto_approve_in_paper: true")
        return 1
    day = today_utc().isoformat()
    plans_dir = state_dir() / "plans"
    rc = 0
    exits = plans_dir / f"exits-{day}.json"
    proposals = json.loads(exits.read_text()) if exits.exists() else []
    full = {pr["symbol"] for pr in proposals if pr["action"] == "exit"}
    for pr in proposals:
        if pr["action"] == "tp" and pr["symbol"] in full:
            continue                      # a full exit covers it
        rc |= subprocess.call([sys.executable, "-m", "scripts.sell", "--symbol", pr["symbol"],
                               "--action", pr["action"]], cwd=ROOT)
    plans = plans_dir / f"plans-{day}.json"
    for c in json.loads(plans.read_text())["candidates"] if plans.exists() else []:
        if c["risk_approved"]:
            rc |= subprocess.call([sys.executable, "-m", "scripts.place", "--plan-id", str(c["plan_id"]),
                                   "--decision", "approve", "--note", "auto: paper pilot rule"], cwd=ROOT)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
