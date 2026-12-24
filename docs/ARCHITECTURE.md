# Architecture and module map

This describes the repository as restored on 24 December 2026 (live scan and original dashboard) and the isolated target in [the master work order](../MASTER_WORK_ORDER.md). It is not a claim that every target component has been built or that research establishes a profitable strategy.

## Current data flow (paper only)

```text
Upstox read-only market data     Scheduled runner and market calendar
   upstox.py / data.py                     scan.yml / holidays.py
            |                                    |
            +----> validated contract/candles <--+
                   contracts.py / strategy.prepare_fut
                              |
               rules and indicators / strategy.py
               config.py / quality.py / live.py
                              |
                    signal + eligibility reason
                              |
             store.py (fixed signal and result records)
            /                  |                 \
Telegram alert           data/signals.json     Excel/analysis
notify.py                data/live_state.json  data/signal_log.xlsx
                              |
                 +------------+-----------------+
                 |                              |
       original live surfaces           snapshot_source.py
       app.py and site.build            snapshot_publish.py
       docs/index.html / LIVE.md               |
                                     validated public snapshot
                                        docs/snapshot.json
                                        data/snapshots/
                                                |
                                        shared read-only model
                                        dashboard_data.py
                                        /                 \
                              dashboard_static.py     dashboard_streamlit.py
                              dashboard_release.py    (not live entry point)
```

The dedicated swing run takes a different route: `swing.yml` invokes
`pullback_alerts.py` to calculate daily candidates, paper entries and exits.
`data/pullback_signals.json`, `data/swing_runs.csv`, and
`data/swing_events.csv` record its state and events. `swing_live.py` adds
read-only prices in `data/swing_live.json`. The scanner may include swing
state in the public snapshot; the snapshot publisher does not calculate
swing trades.

### Entry points and operational boundaries

| File | Responsibility |
| --- | --- |
| [scan_once.py](../scan_once.py) | Scan/exit mode; call live rules and the store; write live state, original HTML and LIVE.md, and send operational summaries. |
| [scan.yml](../.github/workflows/scan.yml) | Scheduled/manual scan loop, separate fast exit checks, swing polling, public-snapshot publication and repository updates. |
| [pullback_alerts.py](../pullback_alerts.py), [swing_live.py](../swing_live.py) | Daily swing rules and intraday read-only price polling, respectively. |
| [scan_guard.py](../scan_guard.py), [swing_watchdog.py](../swing_watchdog.py) | Existing operational checks; scanner watchdog is scheduled in [watchdog.yml](../.github/workflows/watchdog.yml). |
| [app.py](../app.py) | Original live Streamlit dashboard reads current GitHub raw signal/state JSON, with bundled-data fallback; it is not the snapshot-only renderer. |
| [raking/site.py](../raking/site.py) | Original static generator; invoked by scan_once.py; writes docs/index.html and LIVE.md. |
| [run_backtest.py](../run_backtest.py) and root research scripts | Offline/historical analysis. Manual [backtest workflow](../.github/workflows/backtest.yml) records selected outputs. |
| [dashboard-pages.yml](../.github/workflows/dashboard-pages.yml) | Paired snapshot HTML/JSON publisher; currently manual-only, automatic publication disabled after original dashboard restoration. Do not dispatch it as a staging check. |

## Module map

Paths below are relative to the repository root.

| Module(s) | Role and boundary |
| --- | --- |
| `raking/__init__.py` | Package marker. |
| `raking/config.py` | Central index, stock, trading and path settings; existing rules version. Some thresholds still reside in individual strategy/alert modules. |
| `raking/upstox.py`, `raking/data.py` | Read-only market-data client; fetch/caching, instrument and per-day input assembly. |
| `raking/candle_validation.py`, `raking/source_fallback.py` | Validate candle quality, quarantine malformed inputs and label cached data stale; no synthetic prices. |
| `raking/contracts.py`, `raking/holidays.py`, `raking/demo.py` | Dated contract checks, exchange holiday lookup/cache, and deterministic simulated data. |
| `raking/strategy.py`, `raking/quality.py`, `raking/live.py` | Indicator preparation, CE/PE signal conditions, score/eligibility checks, orchestration and paper exits. |
| `raking/hold2.py`, `raking/tier.py`, `raking/tiertrack.py` | Additional hold and tier results/fields; not evidence of independently validated live improvement. |
| `raking/store.py` | Serialized signal storage, fixed signal IDs and updates, Excel output. Authoritative operational signal records; not yet the planned complete typed paper ledger. |
| `raking/notify.py` | Telegram transport and alert formatting/delivery; no broker order placement. |
| `raking/costs.py`, `raking/fills.py` | Date-aware charge and lot helpers, paper/research fill estimates. Not proof that every historical caller has migrated; do not substitute a modeled amount for an unavailable monetary field. |
| `raking/backtest.py`, `raking/research.py`, `raking/analysis.py` | Historical simulations, filter helpers and reporting/Excel analysis. Analysis also serves the original dashboards. |
| `raking/health.py` | Allowlisted, best-effort scan-cycle telemetry; atomically writes health.json without driving trading decisions. |
| `raking/paper_signal.py` | Typed allowlisted paper signal projection and explicit source evidence. |
| `raking/paper_ledger.py`, `raking/paper_scorecards.py`, `raking/paper_risk.py` | Reconciled modeled paper ledger, separate cohort scorecards, informational-only risk summary. |
| `raking/staging_snapshot.py` | New versioned, validated staging-only snapshot; preserves original live contract. |
| `raking/master_option_study.py`, `raking/master_swing_study.py`, `raking/master_weekly.py` | Offline fixed split, costs, cohort and weekly aggregate reports; no live promotion. |
| `raking/shadow.py`, `raking/shadow_runner.py` | Immutable prospective shadow evidence and independent-review readiness guard; no alert or order code. |
| `raking/observation_ledger.py`, `raking/run_registry.py` | Append-only research observations and run manifests. These are not the operational paper trade ledger. |
| `raking/snapshot.py`, `raking/snapshot_publish.py`, `raking/snapshot_source.py` | Allowlisted deterministic snapshot schema/checksum; locked single-writer atomic publication; source freshness metadata, validated previous-good fallback and scanner-side adapter. Snapshot writes are not dashboard responsibilities. |
| `raking/site.py`, `raking/journal.py`, `raking/reports.py`, `raking/swing_tab.py` | Existing static/dashboard HTML, reports, journal and local browser notes. |
| `raking/dashboard_data.py`, `raking/dashboard_recorded.py`, `raking/dashboard_bookmarks.py` | Validated snapshot aggregation, descriptive outcomes and legacy destination helpers, shared by paired renderers. They must not fetch data, alert or change any trade. |
| `raking/dashboard_static.py`, `raking/dashboard_streamlit.py`, `raking/dashboard_release.py` | Snapshot-only renderers and a two-file offline output builder. Present in code but not the original live app/site builder. |

## Target architecture and isolation

The approved goal is **fetch → indicators → strategies → signals → paper
ledger → snapshot → dashboard**. In the current design, eligibility is
logged with the signal and the operational signal store also holds
results. The target separates the typed/explainable signal from a
reconciled paper ledger (including dated costs, slippage and complete
entry/exit fields), publishes only explicitly allowlisted dashboard
values, and gives both staged renderers the same snapshot-backed model.
Missing fields, incomplete cohorts, and stale sources must stay visible;
unavailable amounts are never zero. Research and shadow trials are
offline/alert-free unless independently promoted under the work order.

The new dashboard must be built under `docs/next/` and a Streamlit page
named `next`. It must not overwrite `docs/index.html` or `app.py`, alter
the live scanner by accident, or add network reads of private raw state.
The live switch is a separate, reviewed PR named **SWITCH LIVE
DASHBOARD**, not an incidental result of a staged build. Until then
the restored original live paths stay in place. See
[dashboard-v2-design.md](dashboard-v2-design.md) and
[SNAPSHOT_RECOVERY.md](SNAPSHOT_RECOVERY.md) for prior snapshot work.

### Safe offline verification

From the repository root, use the unit tests and lint commands in the
[README](../README.md#-tests-and-github-actions). To verify the existing
snapshot-only renderer without deploying or touching live outputs, run
`python -m raking.dashboard_release OUTPUT_DIRECTORY` with a new directory
outside the checkout. It validates the stored snapshot and stages only
`index.html` and `snapshot.json`. Do not dispatch production workflows
or run the live scanner to test documentation. No live orders or broker
order APIs belong anywhere in this architecture.

### Alert presentation and delivery (WP-E)

- `raking/telegram_format.py`: pure paper-signal/result formatting; no transport.
- `raking/daily_close.py`: evidence-based daily close summary.
- `raking/live.py`: serialized durable attempt/outcome and bounded retries; see [ALERT_DELIVERY.md](ALERT_DELIVERY.md).

### Versioned staging cockpit (WP-F)

- `raking/next_dashboard_data.py`: strict snapshot and named aggregate readers, shared seven-section presentation model.
- `raking/next_static.py` and `raking/next_streamlit.py`: independent renderers using shared `next_tokens.json`.
- `raking/next_release.py`: explicit local staging artifact generator; not a live publisher.
- `pages/next.py`: separate read-only Streamlit page. See [NEXT_DASHBOARD.md](NEXT_DASHBOARD.md).

### Operations and recovery (WP-G)

- `raking/operations_health.py`: read-only calendar-aware operational telemetry and fixed run metadata; no scan/restart/alert.
- `raking/ledger_backup.py`: validated ledger-only backup/verify; dedicated bot branch, never main or raw-store replay.
- [WORKFLOW_AUDIT.md](WORKFLOW_AUDIT.md) and [RUNBOOK.md](RUNBOOK.md): minimized scopes, operational checks, owner-only credentials, rollback.

- Supplemental F/C2: `raking/index_check_evidence.py` projects the latest fixed index checklist from the explicitly captured local state in the stage builder only; schema v3 and both displays preserve observation/check age independently. Raw stores are never read by either renderer.
