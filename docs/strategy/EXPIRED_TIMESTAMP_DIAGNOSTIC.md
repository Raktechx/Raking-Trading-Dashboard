# Expired daily timestamp diagnostic (#176)

Research-only, read-only diagnostic. No candles or contract keys are written or
printed. Do not use it to change the live strategy or to restart capture.

## Why

2026-12-27 index options capture recorded 400 tasks, 0 newly priced rows:
372 invalid_daily_timestamp, 27 no_observed_candles, 1 expiry discovery gap.
The current provider normalizes aware timestamps to IST and requires midnight
for daily bars; Upstox's official expired-data example is midnight IST, but
actual rejected timestamp shapes were not saved. Rejected does not mean absent.

## Scope and dispatch (only after exact-head review and approval)

On explicitly reviewed main, choose diagnose_index_options in the existing
manual Private backtest data workflow, verify_only=false, offset=0. The same
global concurrency lock and same-run private storage proof apply. Both
ordinary capture and audit jobs skip this choice. Read only the saved schema-2
index options manifest/first batch and select the first invalid_daily_timestamp
record whose stored identity matches the complete canonical task. One logical
expired daily fetch of its last at most 28 calendar days (normal provider
bounded retry/pacing, no multi-year fallback); no saved record or cursor is
modified. Before and after, verify the same-run private storage marker.
No market calls in CI or on branches. Output is only numeric time-of-day and
UTC-offset buckets, counts of missing/duplicate/out-of-range local dates, and
bounded fixed labels. No date, raw candle, instrument key, URL, token, error
payload or artifact. The probe does not run a strategy.

## What next

A returned clock convention is evidence for this single sample, not blanket
permission to truncate all daily timestamps. Independently confirm the
provider convention and intended exchange trading date, test duplicate and
date-boundary behavior, then propose a separate reviewed recovery plan for
the 372 rejected entries. Preserve all existing private immutable batches
and plans; do not silently change the cursor or rewrite history. No ordinary
index options capture until the diagnosis and safe replay plan are approved.
