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
