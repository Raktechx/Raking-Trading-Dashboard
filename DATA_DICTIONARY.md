# Public dashboard data dictionary

This describes the **staging-only paper dashboard** (`docs/next/staging_snapshot.json`, schema 3, contract `staging-paper-3.0`), its independent legacy contract (`docs/snapshot.json`, schema 1), and the offline reports and backup. The live page and producer have not been switched. The schema tables below are also checked by an executable completeness test.

## Shared conventions

- All trades are **paper/recorded models**, not broker fills, orders, realized account returns or recommendations. Options are buy-only; equity swing is long-only. No BTC or crude oil. A pending equity candidate is not a fill. A blocked counterfactual is not an alerted trade.
- Currency is INR (₹); share/option premiums are INR per underlying share/unit, futures levels are index/stock points, quantities are shares or option units (one recorded lot). `R` is dimensionless risk-normalized result. Percent fields explicitly named `pct` are percentage points, not fractions; e.g. 0.5 = 0.5%. Null means unavailable/not applicable, never zero; a measured zero is valid. Empty collections are legitimate but do not imply fresh data. JSON numbers are finite; no NaN/Infinity. CSV unavailable values are blank.
- Calendar days and HH:MM times refer to exchange-local IST (Asia/Kolkata, UTC+05:30), not the reader's timezone. Staging provenance/operational instants normalize to UTC ISO 8601 with an explicit offset; signal timestamps preserve date or minute precision. Never manufacture a minute for a date-only swing or a stale price to fill a gap.
- Each staging signal and ledger row shares the same stable ID, and their key sets must match. Inputs are committed option signal records and the separate swing state, not broker account reads. Validation rejects invalid shape, duplicate keys, non-finite values, unsafe text, future source observations, mismatched hashes and inconsistent totals. Raw tokens, broker instrument keys, chat identifiers, credentials, raw exceptions, and arbitrary source fields are not output. Contract changes require versioning.
- Canonical staging JSON is UTF-8, sorted keys, compact separators, no nonfinite values. SHA-256 is an integrity check, not a signature, access control or proof of the original source's truth.

## Staging contract v3

### Schema: staging.top

| Field | Meaning |
|---|---|
| `schema_version` | Integer 3; staging reader contract. |
| `contract_version` | String `staging-paper-3.0`. |
| `generated_at` | UTC instant of projection; not market-source freshness. |
| `source_observed_at` | UTC last matched source observation or null. |
| `source_id` | SHA-256 canonical JSON of exactly `{"signals": signals, "ledger": ledger}`; stable across identical projections. |
| `source_time_basis` | `explicit_observation`, `matched_legacy_snapshot` (complete matching public legacy projection), or `unavailable` (null observation). |
| `source_freshness_at_build` | `current` when source age ≤15 minutes, `stale` when older, `unknown` when observation absent. Future observation is invalid. Browser/reader rechecks age; fallback is explicitly stale, never promoted by a new build timestamp. |
| `health` | Fixed projected source/component telemetry object below. |
| `operations` | Nullable separately validated watchdog/run telemetry object. |
| `index_checks` | Nullable separately validated latest fixed index checklist; historical observations are not full attempt logs. |
| `signals` | Object keyed by paper ID; one normalized signal record per key. |
| `ledger` | Object keyed by same IDs; one normalized paper ledger record per key. |
| `counts` | Reconciled integer totals across all rows; no pooled monetary results. |
| `reconciliation` | Array of totals per exact group/cohort/model. |
| `content_sha256` | SHA-256 canonical JSON of every other top-level field, including timestamps, health, operations and index checks. |

### Schema: staging.health

| Field | Meaning |
|---|---|
| `reported_at` | UTC recorded cycle finish instant, nullable. |
| `last_scan_at` | UTC recorded last scan update, nullable; not identical to check time. |
| `market_closed` | True/false when known, otherwise null. |
| `components` | Fixed mapping `scan`, `swing`, `snapshot` → `ok`, `error`, `skipped`, `unavailable`. |
| `sources` | Fixed mapping `NIFTY`, `BANKNIFTY`, `SENSEX`, `STOCKS`, `SWING` → feed objects below. |

### Schema: staging.feed

| Field | Meaning |
|---|---|
| `status` | `ok`, `stale`, `error`, `unavailable`, `market_closed`; process success alone is not data success. |
| `last_recorded_check` | Last recorded check UTC instant or null. |
| `last_good_check` | Last successful recorded check UTC instant or null; diagnostic only. |
| `stale_fallback` | Boolean indicating prior good evidence available during current failure; no stale price reuse. |

### Schema: staging.operations

Operations telemetry originates from `data/staging_operations.json` (schema 1), built independently from recorded scanner data, validated public exchange session calendar and fixed read-only GitHub workflow queries. This watchdog never restarts scanning or sends alerts. Null operations means unavailable.

| Field | Meaning |
|---|---|
| `schema_version` | Integer 1 (operations sub-schema). |
| `checked_at` | UTC time of watchdog observation ≤ staging generation. |
| `market_state` | `open`, `closed`, or `unknown`; weekday/normal window intersect confirmed exchange windows. |
| `session_started_at` | UTC known session start, normal-window start if unknown, null if closed. |
| `scan` | Last recorded scan evidence object. |
| `runs` | Fixed workflow mapping: `scan.yml`, `swing.yml`, `dashboard-pages.yml`, `master-weekly-research.yml`, `next-dashboard-checks.yml`, `ci.yml`, `watchdog.yml`, `wake.yml`, `master-operations-health.yml`, `master-ledger-backup.yml`. |

### Schema: staging.operations.scan

| Field | Meaning |
|---|---|
| `last_scan_at` | Newest valid recorded scan timestamp (UTC) or null. |
| `source` | `health`, `live_state`, `unavailable`. |
| `age_seconds` | Watchdog check time minus scan time, seconds; null if missing, negative if future (invalid evidence). |
| `status` | `market_closed`, `missing`, `future`, `opening_grace` (first ≤600s after session start with older prior scan), `stalled` (>600s with confirmed open), `possible_stall` (>600s if calendar unknown), `ok`, or `unknown_calendar`. Diagnostic only. |

### Schema: staging.operations.run

| Field | Meaning |
|---|---|
| `status` | `queued`, `in_progress`, `completed`, `requested`, `waiting`, `pending`, `unavailable`. |
| `conclusion` | Null until completed; `success`, `failure`, `neutral`, `cancelled`, `skipped`, `timed_out`, `action_required`, `stale`, `startup_failure`. Unavailable run uses null. |
| `created_at` | Run creation UTC instant or null. |
| `updated_at` | Last run update UTC instant or null; creation ≤ update ≤ check. |

### Schema: staging.index_checks

| Field | Meaning |
|---|---|
| `observed_at` | Actual most recent stored source update (`updated`) in canonical UTC, no later than checked_at. Freshness ages from this, never a later poll. |
| `checked_at` | Recorded last status check time in canonical UTC; a failed poll can retain older observations. |
| `indexes` | Fixed mapping NIFTY, BANKNIFTY, SENSEX to an index object or null (unavailable); absent conditions are unknown, not failed. |

### Schema: staging.index_checks.index

| Field | Meaning |
|---|---|
| `bar_time_ist` | HH:MM bar time on the observation's exchange-local date, no later than observation. |
| `sides` | Fixed CE and PE lists (empty if unavailable); each has at most six known conditions, no duplicates. |

### Schema: staging.index_checks.condition

| Field | Meaning |
|---|---|
| `name` | Exact allowed trend (VWAP + EMA20/50, optionally 15-min), ATM long build-up, corresponding option writing, range high/low break with/without pullback, volume >20-candle average, or normalized Wide opening range (ATR). |
| `met` | Recorded strict Boolean, not a newly evaluated signal decision. |
| `measured_atr` | Recorded rounded nonnegative opening range / ATR ratio only for the width gate, otherwise null. |
| `threshold_atr` | Recorded positive gate threshold from the same label, null for other conditions. The displayed ratio is rounded; the recorded Boolean preserves the actual decision. |

These data describe the one recorded scan, not all attempted signals, live market status, or current trade eligibility. Schema 1/2 staging artifacts require their original reader or rebuilding from validated current local source.

### Schema: staging.signal

| Field | Meaning |
|---|---|
| `id` | Stable recorded option ID; swing uses `YYYY-MM-DD|SYMBOL`. |
| `instrument_kind` | `option` or `equity_swing`. |
| `symbol` | Recorded underlying/swing symbol. |
| `side` | Option `CE`/ `PE`; equity `LONG`. |
| `group` | Recorded group, nullable; equity `SWING`. |
| `strategy_id` | Explicit recorded strategy identity, nullable, never inferred. |
| `strategy_name` | Explicit recorded strategy display name, nullable. |
| `setup` | Recorded setup label, nullable. |
| `rules_version` | Recorded strategy rules version, nullable; not a strategy identity. |
| `timestamp` | ISO date or IST minute timestamp `YYYY-MM-DDTHH:MM+05:30`. |
| `timestamp_precision` | `date` or `minute`; swing is date-only. |
| `entry` | Recorded underlying futures entry level (points) or equity entry/limit (INR/share), nullable. |
| `stop` | Recorded stop level in same basis, nullable. |
| `targets` | Array of known target levels in same basis; [] if absent. |
| `price_basis` | `recorded_underlying_futures_levels`, `recorded_equity_entry`, `recorded_equity_limit` (not a fill). |
| `option_entry` | Recorded option premium at entry, INR/unit, nullable. |
| `option_stop` | Recorded option stop premium, INR/unit, nullable. |
| `option_targets` | Recorded target option premiums, INR/unit array; [] if absent/equity. |
| `option_exit` | Recorded option exit premium, INR/unit, nullable. |
| `option_contract` | Public recorded display contract, not instrument key, nullable. |
| `option_expiry` | Recorded expiry ISO date, nullable. |
| `option_strike` | Recorded option strike level, nullable. |
| `lot_size` | Recorded option units per lot, positive integer or null; null for equity. |
| `quantity` | Recorded equity shares, positive integer or null; null for option signal. |
| `score` | Recorded numeric quality score 0–100 or null. |
| `grade` | Recorded quality grade text or null. |
| `reasons` | Recorded reason strings, [] if absent. |
| `supporting_notes` | Recorded positive score notes, [] if absent. |
| `adverse_notes` | Recorded negative score notes, [] if absent. |
| `conditions` | Array of recorded condition observations (see below); [] is not evidence all conditions passed. |
| `condition_evidence_available` | Boolean: source supplied explicit conditions/checks. |
| `recorded_status` | `open`, `closed`, `pending` (swing candidate), or null (unknown). |
| `blocked` | Recorded option gate boolean or null; equity null. |
| `block_reason` | Recorded gate explanation, nullable. |
| `recorded_result` | Original result/why text, nullable; not recomputed. |
| `cost_estimate` | Dated estimated option charges on recorded same-session unslipped premiums, INR for recorded lot, nullable; not the ledger's slipped charges. |
| `cost_basis` | `recorded_same_day_premiums_lot_and_date_costs_default_brokerage` when estimate exists, otherwise null. |
| `cost_unavailable_reason` | Null if cost estimate known; otherwise no closed option, missing premium/lot/date, cross-date model, applicable schedule unavailable or equity model unavailable (machine codes below). |
| `rsi2` | Recorded swing RSI(2), 0–100 or null (option null). |

Cost-unavailable codes: `no_closed_option_record`, `missing_recorded_premium_or_lot`, `missing_recorded_exit_date`, `cross_date_cost_model_unavailable`, `applicable_cost_schedule_unavailable`, `equity_cost_model_unavailable`. Equity option-only fields remain null/empty. Strategy ID and price evidence are never invented.

### Schema: staging.condition

| Field | Meaning |
|---|---|
| `name` | Recorded condition name, bounded public text, unique and sorted. |
| `status` | `met`, `failed`, `unknown` from recorded evidence only. |
| `source` | `conditions` or `checks` source field. |

### Schema: staging.ledger

| Field | Meaning |
|---|---|
| `id` | Same stable ID as matching signal object. |
| `group` | `INDEX`, `STOCK`, `SWING`, `UNKNOWN`; no silent cross-group pooling. |
| `symbol` | Same public symbol as recorded signal. |
| `cohort` | `unblocked-recorded` (not necessarily delivered), `blocked-counterfactual` (not traded), `unknown` (e.g. pending equity). |
| `status` | `OPEN`, `CLOSED`, `PENDING`, `UNKNOWN`. |
| `day` | Original signal ISO date. |
| `entry_day` | Option same-session day or actual recorded swing entry date, nullable. |
| `signal_time` | IST HH:MM if recorded, otherwise null. |
| `exit_day` | Valid recorded/same-session exit ISO date, nullable. |
| `exit_time` | IST HH:MM if valid recorded exit, otherwise null. |
| `side` | CE/PE/LONG as for signal. |
| `quantity` | Modeled option lot units or 10 shares for eligible swing; null where absent/contradictory/pending. |
| `entry` | Option entry premium or equity entry INR/unit (not underlying points), nullable. |
| `exit` | Option exit premium or equity exit INR/unit, nullable. |
| `stop` | Recorded premium or equity stop INR/unit, nullable. |
| `gross_pnl` | INR modeled unslipped gross = (exit−entry) × quantity where available; may be known even when net unknown. |
| `fees` | INR dated option transaction charges on slipped premiums, nullable. |
| `slippage` | Adverse modeled INR difference between gross and slipped gross, nullable. |
| `net_pnl` | INR modeled same-session option net = gross − slippage − charges, nullable. |
| `net_r` | Net INR / ((entry−stop) × quantity) when valid, otherwise null. |
| `mfe` | Maximum favorable excursion evidence, reserved nullable; not currently modeled from missing intrabar paths. |
| `mae` | Maximum adverse excursion magnitude evidence, reserved nullable; not currently modeled. |
| `time_in_trade_minutes` | Recorded valid option same-session elapsed minutes, nullable; no minute estimate for date-only swings. |
| `missing_reason` | Null when modeled net exists; otherwise machine reason below. |
| `model` | `option-paper-0.5pct-per-side` or `equity-unverified-costs`. |
| `grade` | Recorded grade or null. |
| `score` | Recorded score 0–100 or null. |
| `strategy_id` | Explicit strategy ID or null; never derived from group/name/version. |
| `rules_version` | Recorded rules version, nullable. |
| `net_basis` | `modeled_same_session_option_premium` or null. |
| `cost_coverage` | `FULL` only when modeled net exists; `MISSING` for unavailable closed costs/results; `NOT_APPLICABLE` for non-closed. |

Option net uses adverse 0.5% per side: paid = entry × 1.005, received = exit × 0.995; dated charges use `raking/costs.py`. Requires valid recorded same-session pair, risk, lot, expiry, close ordering, applicable cost model. Swing has no verified dated equity cost schedule; net, fees, slippage and R remain unknown. No actual fills or broker balances are inferred. MFE/MAE are not populated by inventing a price path.

Missing-reason codes: `not_closed`, `cross_session_exit`, `invalid_exit_time`, `unknown_option_group`, `candidate_not_entered`, `invalid_swing_dates`, `missing_or_invalid_swing_premium_qty`, `invalid_calculation`, `equity_cost_model_unavailable`, `unsupported_slippage`, `invalid_close_timestamp`, `unknown_side`, `unknown_symbol`, `missing_or_invalid_premium_lot`, `missing_or_invalid_option_risk`, `expired_contract`, `unknown_index_lot`, `lot_mismatch`, `invalid_cost_input`.

### Schema: staging.counts

| Field | Meaning |
|---|---|
| `signals` | All normalized records (ledger count = signal count). |
| `closed` | Recorded closed count. |
| `open` | Recorded open count. |
| `pending` | Candidate/unfilled count. |
| `unknown` | Unknown status count. |
| `with_net` | Closed records with modeled net and full cost coverage. |

### Schema: staging.reconciliation

| Field | Meaning |
|---|---|
| `group` | Exact asset group bucket. |
| `cohort` | Exact recording/counterfactual bucket. |
| `model` | Exact cost model bucket. |
| `records` | Number of all records in bucket. |
| `closed` | Closed count. |
| `open` | Open count. |
| `pending` | Pending count. |
| `unknown` | Unknown status count. |
| `priced_closed` | Full-cost modeled net closed count. |
| `missing_closed` | Closed minus priced_closed. |
| `known_net_pnl` | Sum of available modeled net INR among priced closed; null if none (partial subtotal). |
| `net_pnl` | Same INR sum only when every closed record is priced; otherwise null; no priced records means null, not zero. |

Scorecards additionally separate period (close day/ISO week/month) and strategy/grade when selected. Mean net INR/R, win rate, PF, realized drawdown and streaks use complete priced evidence and are withheld for <20 closed; timing metrics require ordered recorded close times. Same-time closes aggregate for curves/drawdown; mixed simultaneous wins/losses do not imply an order for streaks. Win rate = positive net / closed ×100 when expressed as a percent; PF = sum positive INR / absolute sum negative INR, null if no losses. Realized drawdown is peak less subsequent cumulative net, not intrabar mark-to-market risk. See `raking/paper_scorecards.py`.

## Legacy contract (schema 1, contract 1.1 / earlier 1.0)

The existing `raking/snapshot.py` builder and legacy consumers remain separate. Schema 1.0 has the same fields as 1.1 below except `contract_version`, `swing`, and `blocked_signals`, which are absent. Legacy 1.1 retains source result and P&L conventions; it does not automatically use the new cost-normalized staging ledger. Do not splice legacy/staging numbers or infer missing evidence.

### Schema: legacy.top

| Field | Meaning |
|---|---|
| `schema_version` | Integer 1. |
| `contract_version` | String 1.1, absent in older 1.0. |
| `rules_version` | Recorded bounded rules version. |
| `generated_at` | ISO offset timestamp of legacy generation, not guaranteed market last tick. |
| `snapshot_id` | `rules_version|YYYY-MM-DD|sequence`, nonnegative integer sequence. |
| `signals` | Map of public option rows keyed by recorded ID. |
| `trades` | Exact subset of signals with recorded TP, SL, TIME. |
| `swing` | Swing availability and map (1.1 only). |
| `blocked_signals` | Public blocked evidence map (1.1 only); flagged or recorded block reason. |
| `counts` | Option signal/trade/open/blocked counts. |
| `health` | Bounded source name → status map (`ok`, `stale`, `error`, `unavailable`, `market_closed`). |
| `feeds` | Bounded source name → ISO offset timestamp or null map. |
| `content_sha256` | Legacy canonical JSON SHA-256 excluding `generated_at` and hash itself; distinct from staging hash. |

### Schema: legacy.signal

Only present source fields are projected, except required `id` / `day`. Omitted and null are both unavailable; no implied zeros. Same row shape in `signals` and `trades`.

| Field | Meaning |
|---|---|
| `id` | Stable recorded signal ID, mapping key. |
| `day` | ISO trade date. |
| `index` | Recorded underlying/index symbol. |
| `symbol` | Recorded symbol if present. |
| `group` | Recorded group. |
| `side` | Recorded CE/PE. |
| `signal_time` | Recorded time string. |
| `entry` | Recorded underlying entry level. |
| `tp` | Recorded underlying target level. |
| `sl` | Recorded underlying stop level. |
| `exit` | Recorded underlying exit level. |
| `exit_time` | Recorded exit time string. |
| `result` | Recorded OPEN/TP/SL/TIME etc. |
| `r` | Recorded risk multiples, not staging net R. |
| `pnl_net` | Recorded legacy net INR if present, not recalculated by serializer. |
| `grade` | Recorded grade. |
| `score` | Recorded quality score. |
| `block_reason` | Recorded reason. |
| `tg_state` | Recorded entry delivery state (pending, failed, unconfirmed, sent, skipped etc.); absence unknown, not evidence of delivery. |
| `result_state` | Recorded separate result delivery state. |
| `rules_version` | Recorded row rules version. |

### Schema: legacy.counts

| Field | Meaning |
|---|---|
| `signals` | Number of option records. |
| `trades` | Number of recorded TP/SL/TIME option rows. |
| `open` | Number of recorded OPEN option rows. |
| `blocked` | Number of option rows with truthy block reason; not necessarily identical to blocked map size. |

### Schema: legacy.blocked

| Field | Meaning |
|---|---|
| `id` | Existing public signal ID. |
| `index` | Recorded underlying name. |
| `symbol` | Recorded symbol. |
| `group` | Recorded group. |
| `grade` | Recorded grade. |
| `score` | Recorded score. |
| `block_reason` | Recorded gate explanation. |
| `alt_result` | Recorded alternative result, not an execution. |
| `alt_r` | Recorded alternative risk multiple. |
| `signal_time` | Recorded signal time. |

All non-ID fields may be null where absent.

### Schema: legacy.swing

| Field | Meaning |
|---|---|
| `available` | Boolean source available; false requires empty records. |
| `records` | Map keyed by date and symbol. |

### Schema: legacy.swing_record

| Field | Meaning |
|---|---|
| `id` | `signal_date|symbol`. |
| `symbol` | Recorded equity symbol. |
| `side` | LONG. |
| `signal_date` | ISO signal date. |
| `entry` | Recorded entry or pending limit INR/share, nullable. |
| `sl` | Recorded equity stop INR/share. |
| `tp` | Recorded target INR/share. |
| `strength` | Historical Strong if RSI2 <3 before 19 Dec 2026, <2 afterward; otherwise Weak in approved RSI2<5 universe. |
| `status` | pending/open/closed. |
| `exit` | Recorded exit INR/share. |
| `exit_date` | Recorded ISO date, nullable. |
| `result` | Recorded exit reason mapped to TP/SL/TIME or null. |
| `r` | Recorded risk multiples. |
| `net_pnl` | Legacy recorded return × entry × recorded quantity, rounded INR, when closed and inputs exist; **not verified dated equity costs**. |
| `net_return_pct` | Legacy recorded return fraction ×100, closed only. |
| `quantity` | Recorded positive integer shares or null. |

## Backup contract

`paper-ledger-backups` dedicated branch contains a sentinel and `ledger-YYYY-MM-DD.json` immutable UTC-date files. Export is derived from a fully validated staging projection of a captured main revision. `python -m raking.ledger_backup --verify FILE` checks the date, exact allowlists, arithmetic/aggregate reconciliation and backup checksum. Public-only; never a restore of raw signal/store data, credentials, omitted expiry details or actual fills. No live branch/deployment action.

### Schema: backup.top

| Field | Meaning |
|---|---|
| `backup_version` | Integer 1. |
| `captured_at` | UTC capture timestamp; its date determines filename. |
| `source_generated_at` | UTC staging projection generation at or before capture. |
| `source_observed_at` | Matched source observation UTC or null; not fabricated. |
| `source_commit` | Captured main Git SHA (40 lower-hex characters). |
| `ledger` | Same exact public staging ledger schema. |
| `counts` | Same exact reconciled staging counts. |
| `reconciliation` | Same exact group/cohort/model rollups. |
| `sha256` | SHA-256 canonical JSON of every other backup field; corruption detection only. |

## Offline research reports

Files `docs/research/master-options.csv` and `weekly-options.csv` use the same schema. Master study uses the frozen training window Nov 16–Dec 10 2026 and held-out Dec 11 onward; weekly uses the newest committed source and same methodology, not an optimized live strategy. Cells remain separate by visibility, group, filter and slippage. All quantities modeled (one lot); no inferred prices.

### Schema: research.options

| Column | Meaning |
|---|---|
| `split` | Train/held-out study partition. |
| `visibility` | Recorded/unblocked versus blocked counterfactual cohort. |
| `group` | Asset grouping. |
| `filter` | Predeclared study filter/cell, not live rule. |
| `slippage_per_side_pct` | 0/0.5/1% adverse per side. |
| `records` | Matching source record count. |
| `closed` | Closed matching count. |
| `priced_closed` | Closed with complete modeled arithmetic. |
| `days` | Distinct priced source days. |
| `missing` | Closed minus priced. |
| `delivery_confirmed` | Rows with entry delivery state sent and sent_tg true. |
| `delivery_unknown` | Rows with missing/null recorded entry delivery state; failed or unconfirmed states are distinct, not counted here. |
| `gross_inr` | Unslipped gross modeled INR subtotal. |
| `slipped_gross_inr` | Gross after adverse per-side slippage, before fees. |
| `charges_inr` | Dated transaction charges, INR. |
| `net_inr` | Slipped gross less charges, modeled INR subtotal. |
| `gross_r_mean` | Mean unslipped gross R. |
| `net_r_mean` | Mean modeled net R. |
| `profit_factor` | Positive net INR / absolute negative net INR (null with zero losses). |
| `win_rate_pct` | Percent positive net among priced closed. |
| `drawdown_inr` | Realized cumulative net peak-to-trough, INR. |
| `ci_low` | Lower day-block bootstrap 95% mean net R confidence bound, if available. |
| `ci_high` | Upper day-block bound. |
| `evidence` | One of incomplete-priced-coverage, descriptive-insufficient (<20 priced closes or <2 days), positive-lower-bound-exploratory, not-positive-proven. Point estimates can be descriptive with thin coverage; do not treat as performance claims. |

Files `master-swing.csv` and `weekly-swing.csv` share this offline schema. Wide Strong RSI2 research, 10 shares; variants shadow only. Censor train end and available source end. No verified dated equity costs; separate legacy 0.30% cost proxy is explicitly hypothetical, not verified net.

### Schema: research.swing

| Column | Meaning |
|---|---|
| `split` | Train/held-out partition. |
| `variant` | Predeclared hold/trend/liquidity variant. |
| `source_as_of` | Last available archive date. |
| `slippage_pct_per_side` | Adverse per-side percentage (0/0.5/1). |
| `eligible_signals` | Candidates passing variant rules. |
| `busy_excluded` | Eligible candidates excluded while same-symbol position/pending state occupied. |
| `attempted` | Active candidate attempts. |
| `closed` | Resolved modeled closes. |
| `not_filled` | No modeled fill. |
| `unresolved` | Unresolved/censored/incomplete outcomes. |
| `signal_days_closed` | Distinct signal days among closed. |
| `sample_status` | Sample adequacy; <20 closed insufficient. |
| `verified_net_inr` | Verified net INR unavailable (blank). |
| `verified_net_r` | Verified net R unavailable. |
| `verified_net_pf` | Verified net PF unavailable. |
| `verified_net_win_pct` | Verified net win percent unavailable. |
| `verified_net_drawdown` | Verified net realized drawdown INR unavailable. |
| `gross_inr_after_slippage` | Gross INR after adverse slippage, pre-cost. |
| `gross_mean_r` | Mean gross R after slippage. |
| `gross_pf` | Gross profit factor. |
| `gross_win_pct` | Gross positive close percentage. |
| `gross_realized_dd_inr` | Gross realized drawdown INR. |
| `gross_mean_r_ci_low` | Lower day-block confidence bound on gross mean R. |
| `gross_mean_r_ci_high` | Upper bound. |
| `legacy_cost_proxy_inr` | Legacy cost proxy INR subtotal, not verified net. |
| `legacy_cost_proxy_mean_r` | Proxy mean R. |
| `legacy_cost_proxy_pf` | Proxy profit factor. |
| `legacy_cost_proxy_win_pct` | Proxy win percent. |
| `legacy_cost_proxy_realized_dd_inr` | Proxy realized drawdown INR. |
| `proxy_mean_r_ci_low` | Lower day-block proxy mean R confidence bound. |
| `proxy_mean_r_ci_high` | Upper bound. |
| `promotion` | Shadow-only/no-promotion evidence label. |

Reports are generated from committed records/candles using documented date boundaries and no look-ahead or forward fill. Sample adequacy is not proof of future profitability; insufficient evidence must remain visible. See `docs/research/master-options.md`, `master-swing.md`, `weekly.md`, `shadow-protocol.md` for specific study assumptions, coverage and limitations.


### Schema: research.quiet

`docs/research/index-quiet-days.csv` is descriptive spot-price diagnostics, not a traded-option backtest. Archive ends before holdout; actual volume, VWAP, OI, premium/expiry paths and attempt logs are unavailable. The counts are index-days, never observed executions or net profit.

| Field | Meaning |
|---|---|
| `split` | Frozen train or heldout. |
| `index` | NIFTY, BANKNIFTY or SENSEX. |
| `window` | OR15 baseline proxy or OR30 shadow comparison. |
| `threshold` | Prespecified width / prior ATR ratio (0.35, 0.43, 0.50). |
| `observed` | Archive index-days in split. |
| `full_session` | Complete 75-bar regular sessions. |
| `or_atr_known` | Known opening width and strictly prior ATR ratio days. |
| `below_threshold` | Known ratios below threshold; blank when no known ratios. |
| `morning_known` | Complete required morning-window days. |
| `price_break_days` | Known morning price-only range-break days; blank if unknown. |
| `ema_known` | Days with EMA-alignment evidence. |
| `ema_break_days` | Known aligned price-break index-days; blank if unknown. |
| `joint_known` | Index-days with ratio and morning evidence. |
| `passing_width` | Joint-evidence index-days passing width. |
| `passing_width_price_break_days` | Joint width and price-break days. |
| `passing_width_ema_break_days` | Joint width and EMA-aligned break days, unknown when evidence incomplete. |

## Phase 2 staging sidecar (v1, P2-A)

`docs/next/phase2_snapshot.json` is a public, derived, read-only projection, never a live writer. Exact keys: `schema_version` (1), `generated_at` (paired UTC ISO timestamp), `source_observed_at` (nullable paired source observation ISO), `stage_sha256` (SHA-256 of exact Phase 1 snapshot payload), `packages` (reviewed projections only), `content_sha256` (SHA-256 of canonical UTF-8 JSON excluding itself). No capital, private notes, watchlists, broker/account information, raw response or secrets are allowed. Missing or mismatched pair is unavailable; no live substitution.

- `packages.market`: strictly validated index prices/trend/range/ATR, candidate-only breadth, sector/event availability, expiry/holiday/result observations and historical VIX. Full keys, units and provenance: [P2-A market context](docs/PHASE2_MARKET.md).
- `packages.workbench`: keyed by signal ID; recorded signal identity, grade/conditions, underlying/option contract and R levels, costs, timeline, modeled long-option payoff points and break-even. Missing current mark, alert delivery, numeric component scores and threshold evidence remain null. See [P2-B fields, assumptions and formula](docs/PHASE2_WORKBENCH.md).
- `packages.sizing`: public recorded option contract choices and dated fee coefficients, paper policy 1 lot / 10 shares, modeled brokerage/slippage assumptions only. User-specific what-if capital and risk exist only in local browser storage; no persistence or exports include them. See [P2-C sizing and fee model](docs/PHASE2_SIZING.md).
- `packages.journal`: recorded trade rows, evaluated mistake categories with denominator and prior-session review bars only when present, clearly distinguishing underlying futures bars from premium evidence. Local note/tag JSON is private browser data, not part of sidecar. See [P2-D journal schema](docs/PHASE2_JOURNAL.md).
- `packages.analytics`: dimension and distinct group/cohort/model scorecards (strategy, grade, symbol, weekday, hour, expiry distance, regime), priced denominators, day-block net-R confidence intervals, curves/rolling/streaks/distribution/cost drag, shadow evidence or explicit unavailability. See [P2-E analytics fields](docs/PHASE2_ANALYTICS.md).
- `packages.watchlist`: recorded symbols, known indicator values and exact source/condition ages and availability, supported indicators and stale threshold. User watchlist and comparison rules are browser-local JSON only. See [P2-F schema and validation](docs/PHASE2_WATCHLIST.md).
- `packages.lab`: available replay sessions, recorded day/record repricing and sensitivity cells by fixed split/group/cohort/strategy/filter/cutoff/slippage, priced coverage, gross/charges/slippage/net and CI only on adequate evidence, archive and limitations. See [P2-G replay assumptions and fields](docs/PHASE2_LAB.md).
- `packages.trust`: per-source recorded observation time, age/threshold/status; exact reconciliation of signal/ledger counts and cohort monetary totals; recorded validator diagnostics or explicit unavailable production quality log; bounded version/changelog and fixed rollback link. See [P2-H trust fields](docs/PHASE2_TRUST.md).
- P2-I browser-only experience settings: theme/density/large text and selected public-table view/filter stored under a versioned local browser key; not present in any repository artifact. The PWA service worker caches only its staging scope HTML, manifest/icon and validated public snapshot paths; no private state, arbitrary URLs, account data or external requests. See [P2-I experience](docs/PHASE2_EXPERIENCE.md).
- `packages.shadow`: prior-observation regime evidence, separated option and swing shadow study cells, fixed split and honest cost/coverage, source digests, prospective evidence and gates, limitations. See [P2-J shadow study fields](docs/PHASE2_SHADOW.md). Weekly report remains offline and no variant changes live rules.
- P2-K: the sidecar rejects duplicate keys, oversized/nonfinite payloads, forbidden credential fields, invalid market schema, unknown reviewed package fields and mismatched workbench/sizing projections; no user-local data is published. Large inline models are gzip-encoded losslessly for phones; the paired JSON remains canonical and checksummed. Inline script CSP hash is recomputed on each staged render; only same-origin PWA resources permitted. See [P2-K safety](docs/PHASE2_SAFETY.md).
