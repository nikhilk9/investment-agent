# Core and satellite (agreed 16 Dec 2026)

**Decision.** Nikhil's real money goes into a low-cost global index fund in a
UK Stocks & Shares ISA, added monthly. The trading agent stays a paper-only
experiment and only gets real money ($50) once it beats that fund.

**Why.** The breakout agent's backtest made +16.9% against SPY's +51.8% over
2022-25. The index fund is the default; the agent has to earn its way in.

## Core
- Stocks & Shares ISA (gains and dividends tax-free).
- Irish-listed (UCITS) global all-world fund, accumulating. Not US-listed SPY:
  UK platforms block it, and outside an ISA its gains are taxed as income
  because it lacks UK reporting fund status.
- Fixed amount every month; check quarterly; no selling in drawdowns.

## Satellite (this repo)
- Paper only, breakouts only, rules frozen for the pilot (no self-tuning).
- Scored against VT (US-listed total world fund) as the stand-in for the ISA
  fund, because the data feed only has US listings. See `limits.yaml`
  `pilot_gate` and `python -m scripts.scorecard`.

## Gates
1. Paper pilot ends at 20 closed trades or 92 days, whichever comes first.
2. Pass = return after estimated costs above VT, max drawdown no worse than
   VT's, and at least 20 closed trades. Too few trades counts as not passing.
3. Pass: Nikhil decides on going live with $50 (live always needs per-trade
   approval). Fail: stop or redesign; the core is untouched.
4. Scale beyond $50 only after 6+ months of live results that still beat the
   fund, and never above 5 to 10% of the total.
