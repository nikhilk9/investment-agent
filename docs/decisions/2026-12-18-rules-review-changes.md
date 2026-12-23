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

## Update, 23 Dec 2026: universe widened to 500 stocks

Nikhil chose to widen the universe for both real and shadow trades.
`config/universe.txt` is now built by `python -m scripts.build_universe`:
the 500 most liquid US common stocks on Alpaca (median 60-day dollar volume,
smallest about $208m/day, price at least $5, fractionable; funds, ETFs and
leveraged products dropped), plus the 10 broad ETFs. Rebuild quarterly.

Measured on 2022-26 history with the same rules:

| | 109 stocks | 500 stocks |
| --- | --- | --- |
| Shadow trades a month (50-day filter) | ~10 | ~44 |
| Shadow average R, 50 / 100 / 200-day filter | +0.26 / +0.18 / +0.08 | +0.19 / +0.14 / +0.13 |

$50-book backtests (total return / worst drop), 50-day vs 200-day filter:

| Period | 109 stocks, 50d | 109, 200d | 500 stocks, 50d | 500, 200d | VT |
| --- | --- | --- | --- | --- | --- |
| 2016-21 | +93% / -23% | +71% / -30% | +40% / -28% | +57% / -23% | +117% |
| 2022-25 | +36% / -9% | +30% / -11% | +17% / -28% | +63% / -23% | +42% |
| 2026 | +21% / -20% | +8% / -27% | +37% / -15% | +36% / -18% | +6% |

So on 500 stocks the 50-day filter still gives the better average trade,
but the book results flip in two of three periods: the filter choice is not
settled, which is what the side-by-side shadow comparison is for. Both lists
are chosen from today's liquidity, so backtests on either are flattered.

## Update, 23 Dec 2026 evening: market filter back to 200-day

After the 500-stock results, Nikhil chose to switch back: settings v5,
`regime.trend_ma_days: 200`. The wider universe, shadow trades and gate stay.
Shadow trades still compare the 50, 100 and 200-day filters; the scorecard's
verdict uses shadow trades taken under the live (200-day) filter.
