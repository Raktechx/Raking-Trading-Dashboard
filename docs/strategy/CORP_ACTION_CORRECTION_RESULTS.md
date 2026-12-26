# Corporate-action correction: results (Muse, #165)

Research only, paper only. Run 26 Dec 2026 exactly as pre-registered in
`CORP_ACTION_CORRECTION_PREREG.md` (PR #171, merged before this run):
causal re-simulation, flag-B formation-window ineligibility known at the
signal date, flag-A holding-window contamination marked unpriced and kept
in the opportunity denominator, split-crossers purged, full grid reported,
decision cell only long RSI2<2 / 10-session hold. Runner:
`run_corp_action_correction.py`; full output:
`data/corp_action_correction.txt`. Reproduction check first: the original
#169 test cell re-ran at n=151, avg +0.687%/trade, net Rs 777,647.

## Decision cell (long RSI2<2, 10d, Rs 7.5L fixed notional)

| period | opportunity | clean | flag A | win | avg/trade | net | PF | ex-best-3 | best-3 share | max concurrent |
|---|---|---|---|---|---|---|---|---|---|---|
| train 2021-2024 | 240 | 240 | 0 | 50.0% | +0.97% | Rs 1,741,147 | 1.40 | Rs 1,066,887 | 38.7% | 13 |
| test 2025-2026 | 151 | 150 | 1 | 47.3% | +1.09% | Rs 1,228,887 | 1.54 | Rs 729,199 | 40.7% | 18 |

- The single flag-A trade is VEDL (entry 2026-04-27, exit 2026-04-30,
  modelled -60.17%, Rs -451,240), the demerger ex-date gap. It is shown
  separately as unpriced, not counted clean and not silently dropped.
- Flag B blocked 147 would-be signals across the full grid, but 0 in the
  decision cell (train 0, test 0): no decision-cell signal had a >20%
  suspect gap in its 60-session formation window, so the causal busy
  dynamics are unchanged there. 5 split-crossing trades were purged from
  train (none flag A); train opportunity 240 + 5 purged = original 245.
- Bootstrap 95% lower bound on summed net (2,000 resamples, seed 7):
  train month-block Rs -182,237, day-block Rs -429,257; test month-block
  Rs -781,790, day-block Rs -301,760. **Still negative in both periods.**
- Net at 2x slippage: train Rs 1,561,147, test Rs 1,116,387 (still
  positive, but slippage is not the binding uncertainty; variance is).
- Full grid: every short cell remains negative on test avg/trade except
  short RSI2>90/5d (+0.04%, n=1,161); shorts stay dropped. Long cells are
  positive on test avg but are not decision cells and were not selected.

## Verdict

**UNPROVEN, shadow only.** The correction removes the one known fake
loser symmetrically and the candidate's proxy expectancy improves
(test PF 1.29 -> 1.54, avg +0.69% -> +1.09%), but the bootstrap lower
bound remains below zero, best-3 concentration is 40.7% of test net,
max 18 concurrent positions is Rs 1.35 crore notional at fixed sizing,
and this is still an unadjusted-bar proxy with modelled fills, not
as-traded futures contracts. No promotion, no alert, no live step.
Promotion still needs prospective shadow priced closes (n=0 today,
blocked on private storage / #176), boot95 lower > 0, PF > 1.2,
ex-best positive, then Claude final review and Rakesh final approval.

Waiting: ChatGPT independent verification of exact head/numbers; Claude
final review/merge. All six segments remain UNPROVEN.
