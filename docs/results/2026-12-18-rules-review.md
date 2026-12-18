# Rules review, 18 Dec 2026

Full write-up (Claude Doc): https://claude.ai/artifact/NJ112AKKVxQv2dfL5btHLv
Raw numbers: `2026-12-18-rules-review.json`, produced by `scripts/research/rules_review.py`
(SIP daily bars, 109 symbols, $10k simulated book, 5 bps per side).

Key results (total return / worst drop):

| Market filter | 2016-21 | 2022-25 | 2026 (unseen) |
| --- | --- | --- | --- |
| SPY > 200d (current) | +71% / -30% | +30% / -11% | +8% / -27% |
| No filter | +82% / -26% | +25% / -15% | +11% / -27% |
| SPY > 100d | +89% / -25% | +35% / -9% | +13% / -25% |
| SPY > 50d | +93% / -23% | +36% / -9% | +21% / -20% |
| SPY buy and hold | +161% / -34% | +51% / -25% | +8% / -12% |
| VT buy and hold | +117% / -34% | +42% / -26% | +6% / -12% |

Evidence: 566 breakout trades 2016-25, 34.5% winners, mean +0.39R, sd 3.7R.
About 250 (90%) to 360 (95%) trades needed to show the edge is above zero.
With 20 trades, a real edge looks losing 32% of the time. Median closed trades
per 92 days: 17; only 25% of windows reach 20. The screener finds ~27
qualifying breakouts a month; the $50 book takes ~5.

Nothing in settings.yaml or limits.yaml was changed: rule changes wait for Nikhil.
