# Paper pilot setup, 14 Dec 2026 (settings v3)

Nikhil chose: paper trade breakouts only, approving every trade.

## What runs each weekday (UK times)
1. ~13:37 `scripts.manage`: records pilot equity, replaces each position's
   DAY stop order (trailing after a partial take), lists exits that need
   approval (target reached, 20 trading days held).
2. Then `scripts.scan`: plans for new breakouts, sized on the $50 pilot book.
3. Nikhil approves or rejects each plan by 14:15.
4. `scripts.place --plan-id N --decision approve`: DAY limit buy at the top
   of the entry zone (fills only inside the plan) before the 14:30 open.
5. After the open, `scripts.manage --stops-only` puts the stop on new fills.
6. `scripts.sell --symbol X --action tp|exit` when Nikhil approves an exit.

The agent's book is rebuilt from its own tagged Alpaca orders, so the
$100k of paper money and the AAPL position that was already in the paper
account are ignored (and AAPL is never traded). Plans and the journal live in
the project folder `investment-agent-state/`.
Checked on the paper API: tagged limit buy and fractional stop sell are
accepted outside market hours (both cancelled straight away, nothing filled).

Note: from 8 to 27 March 2027 the US opens at 13:30 UK; the run time needs
moving that fortnight.

## Breakout-only backtest, for reference only
These rules were chosen after seeing 2022–2025, so this is NOT a fair test;
paper trading is. 2016–2021: +71.3% (worst drop -30.4%) vs SPY +161.2%.
2022–2025: +30.4% (worst drop -11.0%) vs SPY +51.8% (-24.5%); 216 trades,
36% winners.

## Change, 14 Dec 2026 23:28: no approvals during the paper pilot
Nikhil: "during the pilot, dont wait for approvals". `scripts.auto` now
places every READY plan and every exit proposal straight after the scan
(paper mode only; limits.yaml `approval.auto_approve_in_paper`). Live
trading still needs his approval for every trade.
