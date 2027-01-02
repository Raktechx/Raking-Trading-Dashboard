# Weekly walk-forward paper research

Offline, descriptive and shadow-only. No strategy promotions, real orders or verified fills. Training 2026-11-16 through 2026-12-10, held-out from 2026-12-11. No inference when the necessary source evidence is missing.

## Input provenance

- `data/signals.json` SHA-256: `b95391ec569338c0dfc88aa01580529fabe907ff9986443e0bfa360e55c829da`
- `data/pullback_signals.json` SHA-256: `61c7d418148f5c145450335d2e12fe3fa8ee49e236bf947304adf4b385164978`
- `data/swing_events.csv` SHA-256: `5a6655a937d0890ac42571b18b7ff18d71dac5102e96edee90f773102b8656c0`
- `data/swing_runs.csv` SHA-256: `c7418a0fe969bdaab13c627ca6bc833e37361f9d5f8566efad4aa2117e6484d0`
- `data/swingbars_research.csv.gz` SHA-256: `502d64c5048c7cb41c7068fa234f9424e93020a1350376928323838d28962850`

## Options study

# Master option study — recorded paper signals only

Latest recorded signal day: 2026-12-24. Source SHA-256: `b95391ec569338c0dfc88aa01580529fabe907ff9986443e0bfa360e55c829da`.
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
| heldout | blocked-counterfactual | INDEX | 2 | 2 | 839.73 | 0.60 | unavailable | descriptive-insufficient |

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
| heldout | blocked-counterfactual | SENSEX | all | 1 | 3,547.09 | 2.43 | insufficient |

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
| 2026-12-21 to 2026-12-24 | blocked-counterfactual | INDEX | 1 | 1 | 3,547.09 | descriptive-insufficient |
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
| exit_time | 204 | 7 |
| expiry | 211 | 0 |
| opt_entry | 211 | 0 |
| opt_exit | 204 | 7 |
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

## Swing study

# WP-C6 swing shadow study

- Committed daily archive as of **2026-12-18**; 1 malformed/conflicting rows excluded.
- Fixed train 2026-11-16–2026-12-10; independent held-out 2026-12-11–2026-12-18.
- No future bar may cross a split boundary; pending/open/unknown trades are censored, not assumed closed.
- No point-in-time constituent history: archive selected current-listed shares on full-history average turnover; survivorship and selection bias remain. Historical scores are descriptive only.
- Frozen wide baseline: 10 cr trailing 20-day turnover, price ≥ ₹50, positive signal-day volume, current-universe maturity proxy ≥221 bars and ≥10 cr rolling up to 260 sessions, above SMA200, top 30% 126-session momentum, RSI2 < 2, ATR% ≤8. All indicators use signal-date information only.
- Fixed shadows (no alert or live code): trend above SMA50 with SMA50>SMA200, turnover ≥25 cr, or 5-day time exit; one pending/open per symbol and no capital cap. Entry limit 2% below close next session, 6 ATR stop, 2 ATR target, baseline time exit 10 observed sessions after entry. Gap through entry and stop remains unverified; same-day stop wins, no same-day target assumption.
- Daily candles do not verify actual intraday execution or spread; missing/zero-volume entry or exit bars are unresolved; no forward fill.
- 10 shares; slippage 0/0.5/1% **per side**, adverse both directions. Existing swing COST=0.003 is only a hypothetical 0.15% per-side turnover deduction. raking.costs supports options/futures, not dated equity delivery charges; verified net P&L, net PF/win/drawdown are unavailable. No option-leg prices studied.
- Proxy R uses initial observed entry minus frozen stop; count, unresolved and not-filled are separate. Rate/PF/CI/drawdown withheld below 20 closed; CI resamples 2,000 whole signal-day blocks, not independent trade rows. Day clusters still share overlapping holdings. Drawdown is realized exit-day rupees, not mark-to-market.

## Baseline slippage 0% and variants (legacy cost proxy only)

| Split | Variant | Eligible | Busy | Attempts | Closed | Not filled | Unresolved | Gross ₹ | Legacy proxy ₹ | Proxy mean R / 95% CI |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| train | shadow_baseline_wide | 48 | 11 | 37 | 10 | 24 | 3 | 4,459.90 | 4,269.88 | insufficient data |
| train | shadow_trend50 | 48 | 11 | 37 | 10 | 24 | 3 | 4,459.90 | 4,269.88 | insufficient data |
| train | shadow_liquidity25 | 29 | 7 | 22 | 6 | 15 | 1 | 1,833.80 | 1,742.40 | insufficient data |
| train | shadow_hold5 | 48 | 11 | 37 | 11 | 24 | 2 | 3,771.20 | 3,557.32 | insufficient data |
| holdout | shadow_baseline_wide | 7 | 0 | 7 | 0 | 6 | 1 | N/A | N/A | insufficient data |
| holdout | shadow_trend50 | 7 | 0 | 7 | 0 | 6 | 1 | N/A | N/A | insufficient data |
| holdout | shadow_liquidity25 | 4 | 0 | 4 | 0 | 3 | 1 | N/A | N/A | insufficient data |
| holdout | shadow_hold5 | 7 | 0 | 7 | 0 | 6 | 1 | N/A | N/A | insufficient data |

Full slippage sensitivities and coverage: [weekly-swing.csv](weekly-swing.csv).

## Separate stored-record audit

- Stored state: 0 pending, 9 open, 10 closed records as of 2027-01-01.
- These observed records are a separate paper-record audit, not added to the simulated archive cohort.
- Event archive 2026-12-03–2027-01-01: 44 SIGNAL, 19 BOUGHT, 24 NOT FILLED. Logs are not exhaustive before their start date.
- Record/event logs do not store daily pre-entry turnover, SMA50/200 or complete price paths. They cannot independently establish trend/hold counterfactuals. The 19 Dec universe widening is later than the daily archive endpoint; this is a retrospective fixed-rule shadow, not a reconstruction of then-live settings.

## Decision

**Shadow only.** Missing complete held-out follow-up, a point-in-time universe, executable fill evidence and verified dated equity costs preclude promotion. Preserve the widened universe and the existing Strong-only RSI2<2 Telegram rule. No strategy changes are proposed or applied.

## Phase 2 shadow-only research

Frozen historical split; no live filter, alert, funded trade or promotion.
Prior-only regime classifications are logged here, not written to live state.

| Session | Index | Regime | Prior complete (of 15) | Unobserved weekdays |
|---|---|---|---:|---:|
| 2026-11-16 | NIFTY | range | 15 | 1 |
| 2026-11-17 | NIFTY | range | 15 | 1 |
| 2026-11-18 | NIFTY | range | 15 | 1 |
| 2026-11-19 | NIFTY | range | 15 | 1 |
| 2026-11-20 | NIFTY | range | 15 | 1 |
| 2026-11-23 | NIFTY | range | 15 | 1 |
| 2026-11-25 | NIFTY | range | 15 | 2 |
| 2026-11-26 | NIFTY | range | 15 | 2 |
| 2026-11-27 | NIFTY | range | 15 | 2 |
| 2026-11-30 | NIFTY | range | 15 | 2 |
| 2026-12-01 | NIFTY | range | 15 | 2 |
| 2026-12-02 | NIFTY | range | 15 | 2 |
| 2026-12-03 | NIFTY | range | 15 | 1 |
| 2026-12-04 | NIFTY | range | 15 | 1 |
| 2026-11-16 | BANKNIFTY | trend_up | 15 | 1 |
| 2026-11-17 | BANKNIFTY | trend_up | 15 | 1 |
| 2026-11-18 | BANKNIFTY | trend_up | 15 | 1 |
| 2026-11-19 | BANKNIFTY | range | 15 | 1 |
| 2026-11-20 | BANKNIFTY | range | 15 | 1 |
| 2026-11-23 | BANKNIFTY | trend_up | 15 | 1 |
| 2026-11-25 | BANKNIFTY | range | 15 | 2 |
| 2026-11-26 | BANKNIFTY | range | 15 | 2 |
| 2026-11-27 | BANKNIFTY | range | 15 | 2 |
| 2026-11-30 | BANKNIFTY | range | 15 | 2 |
| 2026-12-01 | BANKNIFTY | range | 15 | 2 |
| 2026-12-02 | BANKNIFTY | range | 15 | 2 |
| 2026-12-03 | BANKNIFTY | range | 15 | 1 |
| 2026-12-04 | BANKNIFTY | range | 15 | 1 |
| 2026-11-16 | SENSEX | trend_up | 15 | 1 |
| 2026-11-17 | SENSEX | range | 15 | 1 |
| 2026-11-18 | SENSEX | range | 15 | 1 |
| 2026-11-19 | SENSEX | range | 15 | 1 |
| 2026-11-20 | SENSEX | range | 15 | 1 |
| 2026-11-23 | SENSEX | trend_up | 15 | 1 |
| 2026-11-25 | SENSEX | range | 15 | 2 |
| 2026-11-26 | SENSEX | range | 15 | 2 |
| 2026-11-27 | SENSEX | range | 15 | 2 |
| 2026-11-30 | SENSEX | range | 15 | 2 |
| 2026-12-01 | SENSEX | range | 15 | 2 |
| 2026-12-02 | SENSEX | range | 15 | 2 |
| 2026-12-03 | SENSEX | range | 15 | 1 |
| 2026-12-04 | SENSEX | range | 15 | 1 |

Recorded options subgroup/slippage cells: 87; missing exposure cells: 24.

| Split | Cohort | Group | Dimension | Bucket | Slip % | Priced n | Modeled net INR | Evidence |
|---|---|---|---|---|---:|---:|---:|---|
| heldout | blocked-counterfactual | INDEX | expiry | before_expiry | 0.0 | 2 | 1049.96 | insufficient_data |
| heldout | blocked-counterfactual | INDEX | expiry | before_expiry | 0.5 | 2 | 839.73 | insufficient_data |
| heldout | blocked-counterfactual | INDEX | expiry | before_expiry | 1.0 | 2 | 629.49 | insufficient_data |
| heldout | blocked-counterfactual | INDEX | prior_market_regime | unavailable | 0.0 | 2 | 1049.96 | missing_exposure |
| heldout | blocked-counterfactual | INDEX | prior_market_regime | unavailable | 0.5 | 2 | 839.73 | missing_exposure |
| heldout | blocked-counterfactual | INDEX | prior_market_regime | unavailable | 1.0 | 2 | 629.49 | missing_exposure |
| heldout | blocked-counterfactual | STOCK | atm_oi_change_5 | at_or_above | 0.0 | 13 | -15589.10 | insufficient_data |
| heldout | blocked-counterfactual | STOCK | atm_oi_change_5 | at_or_above | 0.5 | 13 | -17178.95 | insufficient_data |
| heldout | blocked-counterfactual | STOCK | atm_oi_change_5 | at_or_above | 1.0 | 13 | -18768.81 | insufficient_data |
| heldout | blocked-counterfactual | STOCK | atm_oi_change_5 | below | 0.0 | 8 | -16265.36 | insufficient_data |
| heldout | blocked-counterfactual | STOCK | atm_oi_change_5 | below | 0.5 | 8 | -17433.62 | insufficient_data |
| heldout | blocked-counterfactual | STOCK | atm_oi_change_5 | below | 1.0 | 8 | -18601.89 | insufficient_data |
| heldout | blocked-counterfactual | STOCK | premium_spread_2pct | unavailable | 0.0 | 21 | -31854.46 | missing_exposure |
| heldout | blocked-counterfactual | STOCK | premium_spread_2pct | unavailable | 0.5 | 21 | -34612.58 | missing_exposure |
| heldout | blocked-counterfactual | STOCK | premium_spread_2pct | unavailable | 1.0 | 21 | -37370.70 | missing_exposure |
| heldout | blocked-counterfactual | STOCK | prior_market_regime | unavailable | 0.0 | 21 | -31854.46 | missing_exposure |
| heldout | blocked-counterfactual | STOCK | prior_market_regime | unavailable | 0.5 | 21 | -34612.58 | missing_exposure |
| heldout | blocked-counterfactual | STOCK | prior_market_regime | unavailable | 1.0 | 21 | -37370.70 | missing_exposure |
| heldout | blocked-counterfactual | STOCK | volume_ratio_1_5 | at_or_above | 0.0 | 8 | -14157.48 | insufficient_data |
| heldout | blocked-counterfactual | STOCK | volume_ratio_1_5 | at_or_above | 0.5 | 8 | -15045.73 | insufficient_data |
| heldout | blocked-counterfactual | STOCK | volume_ratio_1_5 | at_or_above | 1.0 | 8 | -15933.99 | insufficient_data |
| heldout | blocked-counterfactual | STOCK | volume_ratio_1_5 | below | 0.0 | 13 | -17696.98 | insufficient_data |
| heldout | blocked-counterfactual | STOCK | volume_ratio_1_5 | below | 0.5 | 13 | -19566.85 | insufficient_data |
| heldout | blocked-counterfactual | STOCK | volume_ratio_1_5 | below | 1.0 | 13 | -21436.71 | insufficient_data |
| heldout | unblocked-recorded | INDEX | expiry | before_expiry | 0.0 | 3 | 6881.51 | insufficient_data |
| heldout | unblocked-recorded | INDEX | expiry | before_expiry | 0.5 | 3 | 6539.78 | insufficient_data |
| heldout | unblocked-recorded | INDEX | expiry | before_expiry | 1.0 | 3 | 6198.06 | insufficient_data |
| heldout | unblocked-recorded | INDEX | prior_market_regime | unavailable | 0.0 | 3 | 6881.51 | missing_exposure |
| heldout | unblocked-recorded | INDEX | prior_market_regime | unavailable | 0.5 | 3 | 6539.78 | missing_exposure |
| heldout | unblocked-recorded | INDEX | prior_market_regime | unavailable | 1.0 | 3 | 6198.06 | missing_exposure |
| train | blocked-counterfactual | INDEX | expiry | before_expiry | 0.0 | 4 | 12869.39 | insufficient_data |
| train | blocked-counterfactual | INDEX | expiry | before_expiry | 0.5 | 4 | 11713.76 | insufficient_data |
| train | blocked-counterfactual | INDEX | expiry | before_expiry | 1.0 | 4 | 10558.14 | insufficient_data |
| train | blocked-counterfactual | INDEX | prior_market_regime | range | 0.0 | 1 | 3338.58 | insufficient_data |
| train | blocked-counterfactual | INDEX | prior_market_regime | range | 0.5 | 1 | 2841.63 | insufficient_data |
| train | blocked-counterfactual | INDEX | prior_market_regime | range | 1.0 | 1 | 2344.69 | insufficient_data |
| train | blocked-counterfactual | INDEX | prior_market_regime | unavailable | 0.0 | 3 | 9530.81 | missing_exposure |
| train | blocked-counterfactual | INDEX | prior_market_regime | unavailable | 0.5 | 3 | 8872.13 | missing_exposure |
| train | blocked-counterfactual | INDEX | prior_market_regime | unavailable | 1.0 | 3 | 8213.46 | missing_exposure |
| train | blocked-counterfactual | STOCK | atm_oi_change_5 | at_or_above | 0.0 | 51 | -27691.26 | not-positive-proven |
| train | blocked-counterfactual | STOCK | atm_oi_change_5 | at_or_above | 0.5 | 51 | -41068.45 | not-positive-proven |
| train | blocked-counterfactual | STOCK | atm_oi_change_5 | at_or_above | 1.0 | 51 | -54445.64 | not-positive-proven |
| train | blocked-counterfactual | STOCK | atm_oi_change_5 | below | 0.0 | 75 | 11605.72 | not-positive-proven |
| train | blocked-counterfactual | STOCK | atm_oi_change_5 | below | 0.5 | 75 | -6548.69 | not-positive-proven |
| train | blocked-counterfactual | STOCK | atm_oi_change_5 | below | 1.0 | 75 | -24703.10 | not-positive-proven |
| train | blocked-counterfactual | STOCK | premium_spread_2pct | unavailable | 0.0 | 126 | -16085.54 | missing_exposure |
| train | blocked-counterfactual | STOCK | premium_spread_2pct | unavailable | 0.5 | 126 | -47617.14 | missing_exposure |
| train | blocked-counterfactual | STOCK | premium_spread_2pct | unavailable | 1.0 | 126 | -79148.74 | missing_exposure |
| train | blocked-counterfactual | STOCK | prior_market_regime | range | 0.0 | 112 | -36299.62 | not-positive-proven |
| train | blocked-counterfactual | STOCK | prior_market_regime | range | 0.5 | 112 | -64947.46 | not-positive-proven |
| train | blocked-counterfactual | STOCK | prior_market_regime | range | 1.0 | 112 | -93595.31 | not-positive-proven |
| train | blocked-counterfactual | STOCK | prior_market_regime | unavailable | 0.0 | 14 | 20214.07 | missing_exposure |
| train | blocked-counterfactual | STOCK | prior_market_regime | unavailable | 0.5 | 14 | 17330.32 | missing_exposure |
| train | blocked-counterfactual | STOCK | prior_market_regime | unavailable | 1.0 | 14 | 14446.57 | missing_exposure |
| train | blocked-counterfactual | STOCK | volume_ratio_1_5 | at_or_above | 0.0 | 68 | -8829.97 | not-positive-proven |
| train | blocked-counterfactual | STOCK | volume_ratio_1_5 | at_or_above | 0.5 | 68 | -25924.25 | not-positive-proven |
| train | blocked-counterfactual | STOCK | volume_ratio_1_5 | at_or_above | 1.0 | 68 | -43018.54 | not-positive-proven |
| train | blocked-counterfactual | STOCK | volume_ratio_1_5 | below | 0.0 | 58 | -7255.57 | not-positive-proven |
| train | blocked-counterfactual | STOCK | volume_ratio_1_5 | below | 0.5 | 58 | -21692.89 | not-positive-proven |
| train | blocked-counterfactual | STOCK | volume_ratio_1_5 | below | 1.0 | 58 | -36130.20 | not-positive-proven |
| train | unblocked-recorded | INDEX | expiry | before_expiry | 0.0 | 8 | 21657.12 | insufficient_data |
| train | unblocked-recorded | INDEX | expiry | before_expiry | 0.5 | 8 | 20019.66 | insufficient_data |
| train | unblocked-recorded | INDEX | expiry | before_expiry | 1.0 | 8 | 18382.21 | insufficient_data |
| train | unblocked-recorded | INDEX | prior_market_regime | range | 0.0 | 7 | 18121.99 | insufficient_data |
| train | unblocked-recorded | INDEX | prior_market_regime | range | 0.5 | 7 | 16652.15 | insufficient_data |
| train | unblocked-recorded | INDEX | prior_market_regime | range | 1.0 | 7 | 15182.31 | insufficient_data |
| train | unblocked-recorded | INDEX | prior_market_regime | trend_up | 0.0 | 1 | 3535.13 | insufficient_data |
| train | unblocked-recorded | INDEX | prior_market_regime | trend_up | 0.5 | 1 | 3367.51 | insufficient_data |
| train | unblocked-recorded | INDEX | prior_market_regime | trend_up | 1.0 | 1 | 3199.90 | insufficient_data |
| train | unblocked-recorded | STOCK | atm_oi_change_5 | at_or_above | 0.0 | 21 | 4586.58 | not-positive-proven |
| train | unblocked-recorded | STOCK | atm_oi_change_5 | at_or_above | 0.5 | 21 | -251.26 | not-positive-proven |
| train | unblocked-recorded | STOCK | atm_oi_change_5 | at_or_above | 1.0 | 21 | -5089.11 | not-positive-proven |
| train | unblocked-recorded | STOCK | atm_oi_change_5 | below | 0.0 | 19 | 23677.23 | insufficient_data |
| train | unblocked-recorded | STOCK | atm_oi_change_5 | below | 0.5 | 19 | 19827.33 | insufficient_data |
| train | unblocked-recorded | STOCK | atm_oi_change_5 | below | 1.0 | 19 | 15977.43 | insufficient_data |
| train | unblocked-recorded | STOCK | premium_spread_2pct | unavailable | 0.0 | 40 | 28263.81 | missing_exposure |
| train | unblocked-recorded | STOCK | premium_spread_2pct | unavailable | 0.5 | 40 | 19576.06 | missing_exposure |
| train | unblocked-recorded | STOCK | premium_spread_2pct | unavailable | 1.0 | 40 | 10888.32 | missing_exposure |
| train | unblocked-recorded | STOCK | prior_market_regime | range | 0.0 | 40 | 28263.81 | not-positive-proven |
| train | unblocked-recorded | STOCK | prior_market_regime | range | 0.5 | 40 | 19576.06 | not-positive-proven |
| train | unblocked-recorded | STOCK | prior_market_regime | range | 1.0 | 40 | 10888.32 | not-positive-proven |
| train | unblocked-recorded | STOCK | volume_ratio_1_5 | at_or_above | 0.0 | 25 | 8364.95 | not-positive-proven |
| train | unblocked-recorded | STOCK | volume_ratio_1_5 | at_or_above | 0.5 | 25 | 3238.73 | not-positive-proven |
| train | unblocked-recorded | STOCK | volume_ratio_1_5 | at_or_above | 1.0 | 25 | -1887.49 | not-positive-proven |
| train | unblocked-recorded | STOCK | volume_ratio_1_5 | below | 0.0 | 15 | 19898.86 | insufficient_data |
| train | unblocked-recorded | STOCK | volume_ratio_1_5 | below | 0.5 | 15 | 16337.34 | insufficient_data |
| train | unblocked-recorded | STOCK | volume_ratio_1_5 | below | 1.0 | 15 | 12775.81 | insufficient_data |

Swing exit/liquidity study cells: 12; verified equity net unavailable.
Prospective journal coverage unavailable to this public report; actual 10 sessions and 20 priced closes plus positive day-block lower bound at every slippage remain mandatory.

- Historical observations do not count toward prospective coverage.
- Regime uses only complete preceding observed spot sessions; weekday gaps are not certified holidays.
- No full eligible-universe exposure or unselected signal counterfactuals.
- Spread requires actual signal-time bid/ask; no quote approximation.
- Swing fee proxy is not verified net; no variant is promoted.
