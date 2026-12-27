# Bounded index-option timestamp recovery (#176)

Research data only. No scanner, strategy, sizing, alert, trading order, account
setting, provider entitlement or dashboard authorization. Existing raw data
remains in the private repository.

## Evidence and scope

Diagnostic run 52097493743 on 86ac7071 returned two timezone-aware daily
candles labelled 09:15 IST; both had valid local dates and no duplicate date.
This identified the cause of the selected rejection, not a general clock
guarantee. The original first 400 frozen-plan tasks are 372 rejected
`invalid_daily_timestamp` (all expired NSE index-option day requests), 27
`no_observed_candles`, one expiry discovery gap; zero rows. The existing chain
and plan are pinned. Other segments not changed.

Accept only midnight or exactly 09:15 IST for this expired NSE index-option
day route; retain the observed clock in the stored timestamp, preserve local
date bounds and timezone, reject mixed daily clocks for the same local date,
reject arbitrary times and malformed candles. Identical equivalent timezones
retain the same IST instant. BSE expired daily, stock options, futures,
listed V3 and intraday retain strict prior behavior until separately evidenced.

## Runbook (after review and explicit merge approval only)

1. Confirm the exact reviewed main commit and no other active private capture.
   Dispatch `repair_index_options`, verify_only=false, offset=0. The same
   private-check proof and global workflow lock apply. Never run locally
   against user credentials.
2. The sidecar is `backtest-data/v1/index_options/recovery-expired-day-v1/`.
   Source audit pins the original manifest, frozen plan, full 16-batch chain
   and exact 372 task IDs. Retry only those tasks, 100 per dispatch maximum,
   time-bounded, atomic immutable repair batch plus cursor. The original
   batches and manifest are not rewritten. Incomplete/fatal/malformed
   response fails safely. Successful empty/explicit instrument-unavailable
   responses are recorded as unavailable; other failures stop the batch.
3. Read the aggregate repair result, verify the cursor and repeat
   `repair_index_options` if in_progress. If a new validation or storage error
   occurs, investigate it; do not blind retry. The completion status
   `verified` means all 372 replay outcomes and repair shards reconcile, not
   that all historical data are available.
4. Independently dispatch `repair_index_options` verify_only=true offset=0.
   This mode uses private storage only; no market credential or capture.
   It reconciles original task identity, repair links, hashes, row/date
   counts, candle timestamp and numerical validation. If not verified,
   do not proceed. Ordinary index-options capture is gated on the verified
   sidecar. Keep all raw provider data private.
5. Resume original `index_options` only after independent review of repair
   evidence. The unprocessed cursor remains unchanged. Base manifest and
   base verify results remain the original attempt record. The normal capture
   log includes base counts and explicitly labelled effective counts
   (effective tasks=base tasks, effective priced=base priced+repair priced,
   effective missing=base missing−repair priced, effective rows=base
   rows+repair rows). For analysis, join the original task ID to at most one
   verified repair row-set and substitute its availability result; include
   underlying base rows and repair rows once. Never add 372 to the original
   task denominator or call all gaps resolved. Gap metadata remains separate
   by original attempt/replay; do not confuse weekday candidates with known
   exchange sessions. Report both audit counts/coverage on #172.

The pin intentionally fails closed for a reset/replaced data archive. This
is a specific one-off repair, not permission to recapture arbitrary history.
No raw provider data, credentials or keys in logs or this PR.
