# V1 private historical-data final audit (#176)

Scope: only the two schema-1 segments (stocks_daily, index_spot). Schema-2
batch verification, acquisition, archive logic, provider, private storage,
workflow, scanner and strategy are unchanged.

A successful bounded verification run checks immutable task/shard bytes,
but a single slice is not a complete-coverage certificate. Use the final
manifest only after acquisition finishes. Run each read-only slice on
reviewed main with `verify_only=true` from offset 0, following
`next_offset` until null; do not skip, overlap, or substitute slices.
Preserve the authentic, successful Actions job JSON output for each slice.
The output contains aggregate task/status/row/observed-date/candidate-gap
metadata and a canonical SHA-256 digest of the manifest, not instruments,
paths or candle rows. A changing manifest aborts a slice. Every successful
slice must refer to the same final manifest digest.

Locally reconcile those aggregate JSON objects in offset order via
`raking.backtest_download.reconcile_v1_verification_slices(slices)`.
The function performs no network requests or writes and refuses missing,
overlapping, differently pinned, non-final or inconsistent slices. The
per-slice limit remains 100; a final manifest fitting one slice is reconciled
automatically. The result `verified_manifest_metadata` means the task
record totals reconcile with the final manifest and each priced record's
shards were independently verified by the original read-only audit. It
does not mean all market sessions/instruments are covered. Candidate
weekday/intraday gaps are record metadata; do not reinterpret them as
confirmed missed exchange sessions. Duplicate rows/task identities across
slices and actual calendar coverage must still be checked during private
research ingestion. `existing` records represent prior archive range
bounds only; audit the original archive bytes and internal gaps separately.
A successful final manifest might have disclosed unavailable windows.
Report those explicitly on #172. No raw private market data or credentials
belong in the public issue, PR, logs, or external tools.

This change neither accelerates nor restarts capture, does not raise
quotas, and does not change a trading strategy or authorize a strategy
promotion. Use existing privacy, rate-limit cooldown and engineering
review gates for verification dispatches.
