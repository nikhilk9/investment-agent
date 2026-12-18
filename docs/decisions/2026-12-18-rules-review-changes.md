# Rules review changes (agreed 18 Dec 2026)

Nikhil approved all four suggestions from the rules review
(`docs/results/2026-12-18-rules-review.md`): "apply all the changes".

1. **Market filter: SPY above its 50-day average** (was 200-day).
   `settings.yaml` `regime.trend_ma_days: 50`, settings version 4.
2. **Shadow trades.** `python -m scripts.shadow` records every qualifying
   breakout since `pilot_gate.start` and plays it out with the same rules,
   no money, tagged with which filters (50/100/200-day) were on. It also
   replays a $50 book per variant: 50, 100 and 200-day filters at 2% risk,
   and 50-day at medium-high risk (3% per trade, 35% cap, 9% total).
   Writes `<state>/shadow.json`. Places no orders.
3. **Gate.** 20 closed real trades = check-in (does the machine work), not a
   verdict. Verdict at 100 closed shadow trades under the live filter or
   183 days. Pass also needs shadow trades averaging above 0R, plus the real
   book beating VT after costs with no worse drawdown.
4. **Risk stays at 2% per trade.** Medium-high is tracked as a shadow book only.

Daily run order: `scripts.manage`, `scripts.scan`, `scripts.auto`, then
`scripts.shadow`; `scripts.scorecard` reads shadow.json.

Measured rate (2022-26 history, 109 symbols): about 12 qualifying shadow
trades a month, about 10 under the 50-day filter. On this universe, 100
closed shadow trades takes roughly 8 to 10 months, longer than the 183-day cap.
