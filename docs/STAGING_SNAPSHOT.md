# Staging paper snapshot contract (WP-D2)

The original live snapshot v1/v1.1, publishers, app and site remain untouched.
The independent `staging-paper-3.0` contract (schema 3; WP-G added nullable operations telemetry, supplemental F adds nullable index checks) can be generated manually:

```sh
python -m raking.staging_snapshot \
  --options data/signals.json --swing data/pullback_signals.json \
  --legacy-snapshot docs/snapshot.json \
  --generated-at '2026-12-24T10:00:00+05:30' \
  --output docs/next/staging_snapshot.json
```

Use the actual build timestamp rather than copying that example. Optionally
pass `--health data/health.json`, `--operations data/staging_operations.json` and `--index-checks data/live_state.json` when those local sources exist. No source file
is altered. Explicit inputs are read again after building to detect concurrent
changes; this is not a guarantee of a transactionally consistent multi-file
source capture, so prefer a single immutable repository revision.

- `source_id`: SHA-256 of the deterministic public signal and ledger records
  (not a raw private file hash), stable when their public contents match.
- `generated_at`: distinct build instant, canonical UTC, included in checksum.
  It never makes a stored observation fresh.
- `source_observed_at`: explicit observation instant or a timestamp from a
  validated legacy snapshot whose whole public signal, trade, blocked, swing
  and counts projection matches the provided source files. If mismatch,
  invalid legacy file or timestamp absent, source observation is null.
  `source_time_basis` records the distinction. The legacy content checksum
  does not independently authenticate timestamp provenance.
- `source_freshness_at_build`: age of source observation at generation;
  display must re-evaluate using `source_freshness` at the current time.
  Unknown time is unknown, not live.
- `health`: fixed source/component labels and supplied timestamps only,
  independent from snapshot observation. No raw error text or arbitrary
  external keys. Missing health yields unavailable statuses, not healthy.
- `operations`: optional validated read-only watchdog observation and allowlisted workflow-run metadata;
  null if absent or invalid. This is independent from the source/build timestamps; older than 10 minutes
  is historical/stale and cannot establish present system status. Stage schema 1/2 artifacts must be rebuilt
  from source or retained with their corresponding old reader; they are not silently upgraded.
- `index_checks`: nullable fixed latest recorded index checklist (NIFTY/BANKNIFTY/SENSEX, CE/PE).
  Preserves the independent actual observation `updated` and later check `checked_at` timestamps, bar time,
  exact allowlisted recorded boolean conditions, and recorded rounded opening-range ratio/threshold.
  Unknown conditions and missing entries are not false; a status poll does not refresh older evidence.
  Invalid optional metadata is unavailable, not a failure of an otherwise valid ledger.
- `signals` and `ledger`: exact C1/D1 public allowlists, stable IDs keyed
  one-to-one. Unknown source strategy ID/check evidence remains absent.
  D1 modeled option net is explicitly labeled same-session paper premium
  model, not fill/delivery proof; 0.5% adverse per-side slippage and date-aware
  costs. Equity net stays null when costs unavailable.
- `counts` and `reconciliation`: recomputed from the exact ledger and
  grouped independently by instrument, recorded/counterfactual/unknown cohort
  and model. Partial `known_net_pnl` is not a complete total; `net_pnl` stays
  null if any closed record lacks net evidence.
- `content_sha256`: SHA-256 over all other fields (including timestamps).
  Strict validation rejects unknown fields, malformed values, mismatched
  identities, arithmetic/net coverage inconsistencies, unreconciled totals,
  and invalid checksum. This detects integrity errors; it is not a digital
  signature or independent authentication of historical records.

Use `read_staging_snapshot` for strict validated input or
`read_staging_for_display(path, now=..., previous_good=...)` when supplied an
explicit separate previously valid **staging** file. It returns a separate
status/reason rather than modifying the original payload. A fallback is
always marked stale, retains its source and build timestamps, and never
repairs or publishes files. The original v1 previous-good file is not a
staging-contract file, and cannot be mistaken for one.

Generation is explicit; nothing automatically writes or deploys a staging
artifact until a separate staging workflow is introduced. The original live
dashboard will not switch to the staging contract without its separate owner-
authorized reviewed SWITCH PR.

When the new cycle-health file is not yet available but the supplied legacy
snapshot exactly matches the current public signal/ledger source projection,
its validated per-feed statuses and recorded checks are used as historical
health evidence (component outcomes and last scan are unavailable; market
closure is asserted only if every core option feed explicitly says closed). This
never upgrades the independent source freshness or claims the market is now
open. With a mismatched/invalid legacy file and no health file, all health
statuses remain unavailable.

The staging contract includes recorded option contract label, strike and expiry
optional fields. Explicit strategy and condition provenance is now attached to
future paper records by the existing evaluated signal path, with no change to
its eligibility or alert conditions. Historical records do not gain invented
strategy identities. Equity records cannot carry the option-only fields.
