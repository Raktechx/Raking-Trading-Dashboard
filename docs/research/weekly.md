# Weekly walk-forward paper research

Offline, descriptive and shadow-only. No strategy promotions, real orders or verified fills. Training 2026-11-16 through 2026-12-10, held-out from 2026-12-11. No inference when the necessary source evidence is missing.

## Input provenance

- `data/signals.json` SHA-256: `cb834aea2e0261a118e6dce434cdcd32b882be85306dc2545732539bcb9fc072`
- `data/pullback_signals.json` SHA-256: `55a1fdd4499e0432d08b9674f81461c27d3c6cc093bd6b264f3127c6e35cca09`
- `data/swing_events.csv` SHA-256: `128482d0eeada5a1df2c4bfe589092d8f1d8f364a260c24c1ed60fc53c1b059f`
- `data/swing_runs.csv` SHA-256: `ff385a032ffcb91e7af67c07b9c571c7b23c43859929248b0213a8bb2d29b02d`
- `data/swingbars_research.csv.gz` SHA-256: `502d64c5048c7cb41c7068fa234f9424e93020a1350376928323838d28962850`

## Options study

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

- Stored state: 1 pending, 5 open, 7 closed records as of 2026-12-23.
- These observed records are a separate paper-record audit, not added to the simulated archive cohort.
- Event archive 2026-12-03–2026-12-23: 29 SIGNAL, 12 BOUGHT, 15 NOT FILLED. Logs are not exhaustive before their start date.
- Record/event logs do not store daily pre-entry turnover, SMA50/200 or complete price paths. They cannot independently establish trend/hold counterfactuals. The 19 Dec universe widening is later than the daily archive endpoint; this is a retrospective fixed-rule shadow, not a reconstruction of then-live settings.

## Decision

**Shadow only.** Missing complete held-out follow-up, a point-in-time universe, executable fill evidence and verified dated equity costs preclude promotion. Preserve the widened universe and the existing Strong-only RSI2<2 Telegram rule. No strategy changes are proposed or applied.
