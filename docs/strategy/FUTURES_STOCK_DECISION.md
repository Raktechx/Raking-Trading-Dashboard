# Stock futures swing: Claude's study and decision (26 Dec 2026)

Research only, paper only. Script: `run_stockfut_research.py`. Full table: `data/stockfut_research.txt` (every cell tried, 36 cells x train/test).

## Method
Daily bars for liquid stocks (60-day median turnover of Rs 100 cr or more, a proxy for the F&O list). Signal at close, entry next open, hold 3/5/10 days, 2xATR14 stop, RSI2 cut-offs 2/5/10, long and short. Costs: dated futures charges from `raking/costs.py` (STT 0.05% sell side from 1 Apr 2026) on a Rs 7.5 lakh contract plus 0.05% slippage per side. Train 2021-2024, test 2025-2026. Proxy model: no contract data, no basis or roll cost beyond charges.

## Results
- **Shorts lose.** Every short cell with 100+ trades is negative or flat on test. Dropped.
- **Long RSI2 below 2, hold 10 days** (same as our live swing rule): train +0.85% per trade, test +0.69% per trade (151 trades, 47% win, about Rs 5,200 per 7.5 lakh trade). Positive in both periods.
- Long RSI2 below 5, hold 10: train +0.82%, test +0.14%. Edge fades as the signal gets looser.
- Loose cuts (RSI2 below 10) with 3-5 day holds show small positives on test but did not hold on train. Not trusted.
- No cell clears the bar: the bootstrap 95% lower bound is negative everywhere (wide, because trade counts are small and stock returns are noisy).

## Decision
1. Drop all short futures strategies.
2. Candidate: **long stock futures, RSI2 below 2, 10-day hold** = our live Strong swing signal executed as a future instead of shares. No new signal logic needed.
3. Status: **shadow only**. Promotion needs 20 priced paper closes with a positive net lower bound on real futures prices. No Telegram alert, no live scan change.
4. Index futures stay dropped. Commodities later.
