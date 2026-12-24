# Phase 2 H — data trust (staging only)

`raking.phase2_trust.build_trust(snapshot, root, now=aware_datetime)` accepts the
validated allowlisted Phase-1 staging contract, not raw trade records. It
returns no private account, broker, alert transport or free-form log contents.
An invalid snapshot is refused; absence never becomes a healthy zero.

| Field | Meaning |
| --- | --- |
| `sources[]` | `source`, recorded `status`, `source_kind`, UTC `observed_at`, `age_seconds`, `stale_after_seconds`, recomputed `freshness`. Timestamp, age and status may be unknown independently. |
| `reconciliation.status` | Reconciled only when signal/ledger identities, totals and hash pass the base contract and exact independent row/count reconciliation agrees. |
| `reconciliation.counts[]` | `metric`, declared snapshot value, independently recomputed value. |
| `reconciliation.signal_rows`, `ledger_rows` | Exact identity counts, not executed orders. |
| `reconciliation.cohorts[]` | Phase-1 ledger rollup fields plus `recomputed_known_net_pnl` (INR), `monetary_match`; cohorts/models are not pooled. |
| `quality_log[]` | `source`, `kind`, `status`, `sample_rows`, `valid_rows`, `quarantined_rows`, `missing_candle_count`, `source_from`, `source_to`, `issues`, `warnings`, `reason`. Null unsupported counts and dates are distinct from measured zero. |
| `build` | Schema/contract version, generated and observed UTC times, validated hashes, stage-only release, bounded plain-text changelog excerpt and fixed rollback path. |
| `notices[]` | Fixed plain-language caveats. |

Source badges use a 900 s stale window for snapshot/feed/check observations and
600 s for operations/last scan (existing Phase-1 thresholds). Age is based on
observed time, not build time or file mtime. A reported error remains unavailable
even if recent; market-closed status is shown separately from data age.

The deployed Phase-1 validators log reason counts while running, but the
available public snapshot does not persist them. Production quarantined and
missing candle counts therefore remain **unavailable**. As a distinct, real
historical diagnostic, the same Phase-1 spot validator is run against a bounded
NIFTY50 daily sample from the committed `data/swingbars_research.csv.gz`; this
does not measure live quarantine, gap counts, or current trading health. On
the captured checkout, 1,479 daily rows (2021-01-01 through 2026-12-18) were
valid, zero quarantined; daily missing-session counts cannot be established
from this sample. No production replay or history reconstruction occurs.

Changelog excerpts are bounded and stripped to plain known-safe headings and
package summaries. See [runbook for rollback](RUNBOOK.md). All figures are
dated paper results; stage-only verification is not deployment approval.
