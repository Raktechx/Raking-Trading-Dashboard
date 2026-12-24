# Phase 2 offline replay and sensitivity lab (P2-G)

**Research only, not a recommendation.** `raking.phase2_lab.build_lab(snapshot, root, now=timezone_aware_datetime)` is read-only and consumes the validated staging snapshot. It reprices already-recorded, valid same-session option closes at 0%, 0.5%, 1% adverse slippage per side using the Phase 1 dated charges and same recorded one lot. The 0.5% case must reconcile to the staging ledger; missing/invalid inputs, unknown or future closes and unverifiable equity net are not reconstructed. No new strategy is executed and no orders, external data or alerts are used.

## Selected-day replay

`replay_days` lists recorded signal dates. `day_replay` contains per-day/strategy ID/group/cohort/model/slippage summaries; `record_replay` provides matching individual rows for a selected date. The explicit strategy ID may be null because the legacy records did not identify it. Each full-price individual close has modeled gross INR, adverse slippage INR, charges INR, net INR and net R; missing evidence retains reason and nulls. In thin daily cells actual modeled totals may be shown descriptively, but no performance/CI claims. Complete priced coverage is required even for aggregate descriptive totals. No archived prices substituted for absent option fills.

## Sensitivity

The fixed dates are **train Nov 16–Dec 10 2026**, **held-out Dec 11 2026 onward**. Pre-window records may appear in daily replay only, labelled outside fixed window. Fixed grid: no score cutoff or score ≥60/65/70/75/80 crossed with all records, grade A, entry at/before 10:00 IST, expiry day (calendar date equality). These use the recorded presignal labels/time/expiry; missing evidence is excluded with count, not guessed. Separate cells by split, cohort, group, model and slippage. No optimization, no selected winning parameter, no reinterpretation of blocked rows as executions. Only complete priced cells with ≥20 closes and ≥2 signal days expose net performance and deterministic day-block 95% CI on mean net R/trade. Zero loss gives PF unavailable. Replay/sensitivity reweight observed records, not a strategy backtest capable of producing new signals.

## Swing archive

The existing Phase 1 master swing CSV is read only for fixed shadow variant coverage (four variants, train/holdout, three slippage cases). Archive as-of date is preserved. Actual equity cost model unavailable: all verified net and CI fields remain null, including daily swing record replay. No cost proxy is relabeled as verified net. The archive cannot establish actual fills or a point-in-time historical universe; no promotion.

## Output contract and limitations

- `day_replay`, `record_replay`, `sensitivity`, `swing_archive` are public allowlisted arrays. `source_id`, `as_of`, `generated_at` identify data and build. `sample_status`, `sample_reason`, `n`, `days`, closed/missing coverage and `ci_basis` make uncertainty visible. `future_record_count` counts future-dated source records excluded from replay.
- Monetary values are INR, R dimensionless, slippage percentage points, dates IST. All unknown values remain null.
- Pinned source: 224 records, 210 closed, 203 fully priced option closes, 27 recorded signal dates, 609 repriced option cases at three slippage levels. This does not prove historical strategy coverage, true broker fills or future profits.
