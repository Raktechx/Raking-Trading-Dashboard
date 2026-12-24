# Master option study — recorded paper signals only

Latest recorded signal day: 2026-12-24. Source SHA-256: `cb834aea2e0261a118e6dce434cdcd32b882be85306dc2545732539bcb9fc072`.
Source records: 211. Train 2026-11-16–2026-12-10; held-out from 2026-12-11 through latest source day.

## Model and validity

- One recorded lot, long CE/PE only; historical premiums are recorded approximations, not confirmed fills. Index lots cross-checked by expiry against cost module; stock lot uses recorded contract lot (no independent historical registry).
- Gross = (recorded exit − entry) × lot. Adverse slippage on both sides: buy × (1+s), exit × (1−s); fees from raking/costs.py on those prices/signal day, conservative ₹80 round-trip brokerage. Net R divides net INR by original (option entry − option stop) × lot, not underlying R. Missing/invalid prices, lots, risk or dates excluded and counted; no imputation.
- Day-block bootstrap (1,000 deterministic resamples of signal days) gives percentile 95% interval of mean net option R/trade. Cells need ≥20 priced closed records and ≥2 distinct days; smaller cells are descriptive only. Multiple comparisons are exploratory, not adjusted significance; no selection or promotion on held-out results.
- Drawdown is realized net INR on ordered same-day recorded close times, aggregating same-minute ties. Intraday semantics from `strategy.simulate` (same-day filter) and `live.fast_exits` (today signals); no overnight h2 or alt outcomes included. Invalid close timestamps exclude unverifiable dated costs. Incomplete closed-price coverage withholds drawdown and any positive-evidence status. No equity capital assumption or mark-to-market curve.
- Blocked counterfactual and unblocked recorded outcomes are never pooled. Missing block flag means unblocked under legacy store semantics, not confirmed delivery. Actual sent status counted separately, unknown not assumed sent. Mixed/unknown rules versions remain in observations; no causal claim.

## Baseline cohorts (0.5% slippage per side)

| Split | Visibility | Group | Records | Priced closed | Net INR | Mean net R | CI | Evidence |
|---|---|---|---:|---:|---:|---:|---|---|
| train | unblocked-recorded | STOCK | 40 | 40 | 19,576.06 | 0.07 | -0.408–0.452 | not-positive-proven |
| train | unblocked-recorded | INDEX | 8 | 8 | 20,019.66 | 1.08 | unavailable | descriptive-insufficient |
| train | blocked-counterfactual | STOCK | 133 | 126 | -47,617.14 | -0.22 | -0.723–0.184 | not-positive-proven |
| train | blocked-counterfactual | INDEX | 4 | 4 | 11,713.76 | 1.91 | unavailable | descriptive-insufficient |
| heldout | unblocked-recorded | STOCK | 0 | 0 | unavailable | unavailable | unavailable | descriptive-insufficient |
| heldout | unblocked-recorded | INDEX | 3 | 3 | 6,539.78 | 2.19 | unavailable | descriptive-insufficient |
| heldout | blocked-counterfactual | STOCK | 21 | 21 | -34,612.58 | -0.86 | -1.139–-0.172 | not-positive-proven |
| heldout | blocked-counterfactual | INDEX | 2 | 1 | -2,707.37 | -1.23 | unavailable | descriptive-insufficient |

## Stock A/B and index-specific recorded outcomes (0.5% per side)

| Split | Visibility | Group | Filter | Priced closed | Net INR | Mean net R | CI |
|---|---|---|---|---:|---:|---:|---|
| train | unblocked-recorded | STOCK | grade=A | 40 | 19,576.06 | 0.07 | -0.408–0.452 |
| train | unblocked-recorded | NIFTY | all | 2 | 6,892.74 | 2.05 | insufficient |
| train | unblocked-recorded | BANKNIFTY | all | 5 | 16,068.08 | 1.19 | insufficient |
| train | unblocked-recorded | SENSEX | all | 1 | -2,941.16 | -1.43 | insufficient |
| train | blocked-counterfactual | STOCK | grade=A | 44 | -155.73 | 0.05 | -0.301–0.343 |
| train | blocked-counterfactual | STOCK | grade=B | 69 | -30,634.83 | -0.37 | -1.219–0.217 |
| train | blocked-counterfactual | NIFTY | all | 1 | 7,336.17 | 3.99 | insufficient |
| train | blocked-counterfactual | BANKNIFTY | all | 2 | -1,003.96 | -0.20 | insufficient |
| train | blocked-counterfactual | SENSEX | all | 1 | 5,381.56 | 4.04 | insufficient |
| heldout | unblocked-recorded | NIFTY | all | 1 | 4,373.06 | 3.90 | insufficient |
| heldout | unblocked-recorded | BANKNIFTY | all | 1 | -2,225.94 | -1.18 | insufficient |
| heldout | unblocked-recorded | SENSEX | all | 1 | 4,392.66 | 3.86 | insufficient |
| heldout | blocked-counterfactual | STOCK | grade=A | 10 | -11,394.90 | -0.72 | insufficient |
| heldout | blocked-counterfactual | STOCK | grade=B | 8 | -14,587.16 | -0.88 | insufficient |
| heldout | blocked-counterfactual | NIFTY | all | 1 | -2,707.37 | -1.23 | insufficient |
| heldout | blocked-counterfactual | SENSEX | all | 0 | unavailable | unavailable | insufficient |

Interpretation: compare A/B only within the same visibility and split. Missing grade rows mean no recorded sample; a profitable point estimate with overlapping or missing intervals does not establish an edge. No unblocked stock observations in a held-out interval means no validation of a stock trade policy, not zero profit.

## Successive out-of-sample weeks (0.5% per side)

Training remains frozen; no re-selection on held-out weeks. The last week may be partial; empty recorded cohorts do not prove the scanner ran or no qualifying signals existed.

| Source-date window | Cohort | Group | Records | Priced closed | Net INR | Evidence |
|---|---|---|---:|---:|---:|---|
| 2026-12-11 to 2026-12-13 | unblocked-recorded | STOCK | 0 | 0 | unavailable | descriptive-insufficient |
| 2026-12-11 to 2026-12-13 | blocked-counterfactual | STOCK | 1 | 1 | -2,755.81 | descriptive-insufficient |
| 2026-12-11 to 2026-12-13 | unknown | STOCK | 0 | 0 | unavailable | descriptive-insufficient |
| 2026-12-11 to 2026-12-13 | unblocked-recorded | INDEX | 0 | 0 | unavailable | descriptive-insufficient |
| 2026-12-11 to 2026-12-13 | blocked-counterfactual | INDEX | 0 | 0 | unavailable | descriptive-insufficient |
| 2026-12-11 to 2026-12-13 | unknown | INDEX | 0 | 0 | unavailable | descriptive-insufficient |
| 2026-12-14 to 2026-12-20 | unblocked-recorded | STOCK | 0 | 0 | unavailable | descriptive-insufficient |
| 2026-12-14 to 2026-12-20 | blocked-counterfactual | STOCK | 18 | 18 | -36,624.97 | descriptive-insufficient |
| 2026-12-14 to 2026-12-20 | unknown | STOCK | 0 | 0 | unavailable | descriptive-insufficient |
| 2026-12-14 to 2026-12-20 | unblocked-recorded | INDEX | 0 | 0 | unavailable | descriptive-insufficient |
| 2026-12-14 to 2026-12-20 | blocked-counterfactual | INDEX | 1 | 1 | -2,707.37 | descriptive-insufficient |
| 2026-12-14 to 2026-12-20 | unknown | INDEX | 0 | 0 | unavailable | descriptive-insufficient |
| 2026-12-21 to 2026-12-24 | unblocked-recorded | STOCK | 0 | 0 | unavailable | descriptive-insufficient |
| 2026-12-21 to 2026-12-24 | blocked-counterfactual | STOCK | 2 | 2 | 4,768.20 | descriptive-insufficient |
| 2026-12-21 to 2026-12-24 | unknown | STOCK | 0 | 0 | unavailable | descriptive-insufficient |
| 2026-12-21 to 2026-12-24 | unblocked-recorded | INDEX | 3 | 3 | 6,539.78 | descriptive-insufficient |
| 2026-12-21 to 2026-12-24 | blocked-counterfactual | INDEX | 1 | 0 | unavailable | descriptive-insufficient |
| 2026-12-21 to 2026-12-24 | unknown | INDEX | 0 | 0 | unavailable | descriptive-insufficient |

## Coverage and research limits

| Source field | Present | Missing |
|---|---:|---:|
| score | 211 | 0 |
| grade | 211 | 0 |
| rules_version | 43 | 168 |
| setup | 207 | 4 |
| nifty_trend | 142 | 69 |
| vix_at | 5 | 206 |
| volume_x | 211 | 0 |
| atm_oi_pct | 211 | 0 |
| or_width_atr | 8 | 203 |
| signal_time | 211 | 0 |
| exit_time | 203 | 8 |
| expiry | 211 | 0 |
| opt_entry | 211 | 0 |
| opt_exit | 203 | 8 |
| lot_size | 211 | 0 |
| opt_sl | 211 | 0 |
| tg_state | 3 | 208 |
| tier | 13 | 198 |
| rel_strength | 35 | 176 |
| spread | 0 | 211 |
| strategy_id | 0 | 211 |

## Studies and next evidence

- CSV includes prespecified score cutoffs 60/65/70/75/80, grades, VIX 13 boundary, recorded Nifty trend, entry before/after 10:00, volume and OI proxies, and unknown buckets by group/cohort/split. Entry features only; no exit-derived filtering. The CSV is not a backtest of relaxed filters; overlapping cells are descriptive cohorts of existing records.
- Grade-specific stock B/A outcomes are in the separate recorded cohorts and split; no promotion based on these observations. VIX/market trend and liquidity coverage limits in the table apply. Spread and actual fills are absent; OI change and volume multiplier are proxies, not executable liquidity.
- NIFTY/BANKNIFTY/SENSEX have separate CSV cells. Missing full scan/candle attempts means quiet-day/no-signal denominators cannot be reconstructed from signals.json. Absent records do not mean scanner ran or no candidate qualified. Opening-range/VWAP/EMA/expiry/ATM variants require frozen candle + option-chain histories and exact contract timestamps; not simulated here. Proposed future shadow specs: baseline vs one change at a time in OR width, EMA/VWAP confirmation, expiry-day eligibility and premium sanity, log all candidate failures and fills by variant; no alerts; ≥10 trading days shadow plus untouched forward evaluation before any owner/lead review.
- No real execution, no live strategy change, no recommendation to loosen filters. Re-run with `python -m raking.master_option_study --signals data/signals.json --output-dir docs/research`.
