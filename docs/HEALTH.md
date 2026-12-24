# Scan-cycle health telemetry (WP-A5)

The scan workflow records one small, allowlisted operational status at the end of each
full five-minute scan cycle and at the successful market-close snapshot. It is
written to `data/health.json` atomically and included in the existing bot commit.
The original dashboard and scan decision rules are unchanged. The staging System
page will consume this schema in WP-F; existing dashboards do not need it.

| Field | Meaning |
|---|---|
| schema_version | Health contract version (2) |
| cycle_started_at / cycle_finished_at | UTC runner cycle timestamps |
| last_scan_at | Last valid recorded scan timestamp (IST), or null |
| market_closed | Explicit market-closure observation |
| components | scan, swing, snapshot subprocess outcome: ok/error/skipped |
| sources | Fixed NIFTY, BANKNIFTY, SENSEX, STOCKS status and last recorded check, last good check and stale-fallback flag; not independent feed timestamps |
| error_counts | Per-cycle source/component 0 or 1 and totals; not lifetime totals |

Successful exit of a scanner subprocess alone does not imply fresh feeds.
A failed or missing current scan check cannot mark a source healthy. Scanner
status strings, exception content, instruments, environment variables
and credentials are never copied into the health payload or structured log.
Missing telemetry is visible as unavailable; a health write failure only warns
and does not stop alerts, the scan, or snapshot publishing.

Rollback: revert the WP-A5 scan workflow hunk to restore its previous invocation;
the optional health file does not drive scanner decisions. No secret rotation or
live dashboard switch is required.

## Staging-only operations observation (WP-G)

`data/staging_operations.json` is a separate atomic allowlisted record. The
main-only operations workflow checks the last stored scan update during known
NSE/BSE regular or shortened hours: >600 seconds is stalled, unknown calendar
can only say possible stall, and missing/future timestamps remain explicit.
At opening there is a 10-minute grace for prior-session updates. The workflow
records fixed latest run statuses and timestamps; no broker credentials,
Telegram sends or scanner dispatches. It commits only this telemetry on normal
fast-forward, separately from scanner `health.json`. The stage snapshot v2
presents the observation with a separate 10-minute freshness and recorded
status; old observations are not current. No automatic dashboard release or
actual runs are implied before Claude merges this work.
