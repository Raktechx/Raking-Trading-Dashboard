# Index futures research results (issue #165)

Research only, paper only. **Verdict: drop / shadow only — no candidate
passed the pre-registered pass bar; edge not proven. No live, scanner,
dashboard, execution or Telegram change. Stock futures not started**
(Claude card: only after index results; these results do not justify
promoting any index cell, so stock-futures work needs a fresh Claude card).

## Method and limits

- Pre-registered in issue #165 (Claude card 8090197583, Muse
  pre-registration 8090262020) before results: signal day T close, entry
  T+1 open, holds 2/3/5/10 trading days (entry day = day 1), 2×ATR14
  stop (gap-through fills at open), R = net points / stop distance,
  non-overlapping per symbol/candidate/hold, long/short separate.
- Candidates: (a) RSI2 trend pullback (long: close > EMA50 and RSI2 < 10;
  short mirror), (b) 20-day range breakout, (c) 20/50 EMA trend filter
  applied to both (reported as A+C and B+C).
- Data: cached intraday index bars resampled daily — NIFTY/BANKNIFTY
  1,221 bars, SENSEX 1,222 bars, 2022-01-03 to 2026-12-04. There are no
  contract-wise futures bars in the repo, so this is an
  **underlying-proxy model, not traded futures fills**; basis is
  unverifiable from cache.
- Net: futures charges via `raking.costs.fut_charges_detail` (short side:
  sell leg is entry, so STT follows entry) + slippage 0.05%/side
  conservative headline (0.02% base in the full table) + roll allowance
  (0.02% of entry + roll-leg charges) when a month-end last-Thursday
  expiry falls inside the hold.
- Rupees use a **fixed-lot sensitivity** (NIFTY 65, BANKNIFTY 30,
  SENSEX 20) for all years because dated lot history covers only 2026+;
  margin is a ~12% of notional sensitivity, not verified SPAN/ELM.
- Walk-forward train 2022–2024 / test 2025–2026; month-block bootstrap
  95% for total net. Full table: `data/futures_research.txt`, generated
  by `run_futures_research.py`.

## Headline test-period (2025–2026) results, conservative costs

Best cells by total net still fail the pass bar (bootstrap lower bound
must be > 0):

| Candidate | Dir | Hold | n | Win% | PF | Avg R | Total R | Net ₹ | Boot 95% ₹ |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| B breakout | long | 5 | 46 | 47.8 | 1.47 | +0.030 | +1.38 | +202,737 | [-524,299, +1,205,944] |
| B breakout | long | 10 | 41 | 41.5 | 1.21 | -0.020 | -0.84 | +122,673 | [-657,779, +1,263,233] |
| A+C | long | 10 | 47 | 44.7 | 1.12 | -0.021 | -1.00 | +74,270 | [-564,158, +820,014] |
| B breakout | long | 3 | 61 | 44.3 | 1.13 | +0.015 | +0.90 | +73,827 | [-676,325, +1,049,507] |
| A pullback | short | 2 | 81 | 49.4 | 1.04 | -0.025 | -1.99 | +26,475 | [-615,782, +797,791] |

Every other test cell is net-negative under conservative costs, and
**no cell has a bootstrap lower bound above zero**. Several positive
rupee totals have negative total R (lot-size mix across indices), and
ex-best-3 totals are negative for every test cell — results are
outlier-driven, not a stable edge. Short breakout cells are the worst
(e.g. B short hold10 test: n=36, -6.13R, -₹431,099).

## Verdict

**Drop these candidates as specified; do not promote, do not add to the
live scanner.** A shadow test would need Claude to pick a cell despite
the failed pass bar, which this evidence does not support. Any future
futures work should first obtain contract-wise futures bars, dated lots
and verified margin, then pre-register again. Promotion gate from the
brief (20 priced shadow closes, positive net lower bound, stable
sessions) is unchanged and unmet.
