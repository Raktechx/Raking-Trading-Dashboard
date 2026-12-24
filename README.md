# Raking the Trader — paper research dashboard

A market-data and paper-trading research cockpit for NIFTY, BANKNIFTY and
SENSEX index options, NSE F&O stock options, and cash-equity swing candidates.
It records signals, modeled outcomes and evidence, and delivers Telegram alerts.
**Options buying only (CE/PE), one lot per option signal; equity swing is
10 shares. No selling/writing options, no real trades or broker order APIs.**
BTC and crude oil are excluded. This is a research tool, not investment advice.

## Dashboards

| Surface | Where | Purpose |
|---|---|---|
| Original Streamlit | [raking-the-trader.streamlit.app](https://raking-the-trader.streamlit.app/) | Existing live paper dashboard, `app.py` |
| Original Pages | [GitHub Pages](https://raktechx.github.io/Raking-Trading-Dashboard/) | Existing live page, `docs/index.html` built by `raking/site.py` |
| Original live status | [LIVE.md](LIVE.md) | Short recorded status from the scanner |
| Next preview | `docs/next/index.html`, `pages/next.py` | Separate static and Streamlit staging renderers |

The new dashboard is **staging only**. Work packages in
[MASTER_WORK_ORDER.md](MASTER_WORK_ORDER.md) have separate implementation PRs.
Only a separate **SWITCH LIVE DASHBOARD** PR after independent Muse verification
and Claude approval can replace the original. Do not deploy a preview by
overwriting the live page or changing hosting settings. See
[runbook and rollback](docs/RUNBOOK.md) for availability issues.

## Paper rules and research

The current detailed reference is [STRATEGIES.md](STRATEGIES.md); historical rules/change notes remain in [STRATEGY.md](STRATEGY.md). Implementation
constants are in `raking/config.py` and `raking/strategy.py`. The master work
does not change thresholds or promote new variants. The current options
strategy evaluates five-minute near-month futures candles (volume/VWAP/EMA
come from futures), spot-derived ATM strikes, option premium/OI build-up,
opening-range breakout, trend, volume and stop/target checks. CE and PE
signals are buys; writing observed in the market is input evidence, not an
order. Grade A eligible signals are alerted; weak stock-option signals are
not. Swing Telegram signals remain Strong only (RSI2 < 2), with candidate and
outcome evidence distinct. Paper risk totals are informational, not a new
signal cap. Read the source rules rather than changing a parameter to match
a report.

The offline studies use the prescribed 16 Nov–10 Dec training split and
11 Dec onward holdout, a minimum 20 closed trades per cell, day-block 95%
confidence intervals, and 0/0.5/1% slippage sensitivity where costed evidence
exists. Insufficient or unavailable observations remain explicit; a promising
historical cell cannot automatically promote a live rule. See
[options studies](docs/research/master-options.md),
[swing studies](docs/research/master-swing.md), [quiet-index price diagnostics](docs/research/index-quiet-days.md),
[weekly walk-forward report](docs/research/weekly.md) and
[prospective shadow protocol](docs/research/shadow-protocol.md).

## Architecture and data trust

**Fetch → indicators and strategy conditions → paper signals and
eligibility reasons → paper ledger → validated public snapshot → dashboard.**

Upstox is a read-only data source; Telegram sends notifications only. The
scanner remains the original snapshot writer. The next renderers consume the
same allowlisted, validated staging schema v3 projection, never raw states or credentials. The latest recorded 36 index condition ticks are displayed with observation time distinct from status-check time.
Modelled paper records are not exchange fills. Historical conditions, strategy
IDs, candle paths and source timestamps are not invented when absent.

- **Freshness:** source observation time is distinct from generation time;
  a rebuilt snapshot cannot make stale observations live. Missing, stale,
  invalid, future-dated and market-closed states are distinct. Same-cycle
  health/status checks are not independent feed timestamps. The operational
  monitor flags a known-session update gap over 10 minutes; an unexecuted or
  stale monitor is unknown, not healthy.
- **Net result:** option net uses recorded same-session premiums, one lot,
  dated option charges plus 0.5% adverse modeled slippage per side. The
  counterfactual results of blocked signals remain separate from unblocked
  paper records; neither is verified execution/P&L. Equity-swing net is
  unavailable without verified dated equity costs. Unknown net is not zero.
  Historical legacy R or cost proxies are not verified net.
- **Integrity:** snapshots have strict versions, checksums, validation and
  explicit stale fallback for separately validated previous-good evidence.
  Checksums detect inconsistency, not source authenticity.

See [architecture/module map](docs/ARCHITECTURE.md),
[data reliability](docs/DATA_RELIABILITY.md),
[cycle health](docs/HEALTH.md),
[signal projection](docs/PAPER_SIGNAL_MODEL.md),
[paper ledger](docs/PAPER_LEDGER.md),
[staging contract](docs/STAGING_SNAPSHOT.md),
[snapshot recovery](docs/SNAPSHOT_RECOVERY.md), [Telegram delivery](docs/ALERT_DELIVERY.md), [data dictionary](DATA_DICTIONARY.md), and [master build/acceptance record](docs/MASTER_BUILD_STATUS.md).

## Run locally

Use Python 3.11+ (CI uses 3.12). On Windows, `Start Dashboard.bat` starts
the original app; `Run Backtest.bat` runs a backtest and opens its report;
`Run Tests.bat` runs the code checks. The legacy app has a demo mode for
simulated data; demo observations are not real market evidence. For
investigation avoid starting additional live scan or alert producers.

For a **read-only staging preview**, from a clean, isolated checkout of the
reviewed revision with approved dependencies installed:

```sh
python -m pip install -r requirements.txt
python -m raking.next_release --output-dir docs/next
python -m http.server 8000 --directory docs/next --bind 127.0.0.1
# Open http://127.0.0.1:8000/ in a browser.
# In another terminal, from the same checkout:
streamlit run pages/next.py --server.address 127.0.0.1
```

Use committed sources from one immutable revision. No network credentials
are needed to build this preview. This generates a local pair only; don't
commit incident-generated files or publish over the original. Seven staging
sections: Today, Signals, Paper Trades, Strategies, Swing, Research and
System. Both renderers share design tokens and canonical values, with
dark/light, filters, safe CSV and print. See
[staging dashboard details and browser evidence](docs/NEXT_DASHBOARD.md).

## Operations and security

The existing GitHub Actions scanner runs about every five minutes during
expected market hours, subject to source availability, session calendar and
runner scheduling. Its long-running self-chaining workflow and serial
concurrency are intentional. It records paper signals and outcomes,
sends eligible alerts and summaries, and publishes the original snapshot.
A successful workflow or awake page alone does not prove fresh data.
Never run duplicate producers against production.

The owner manages existing Upstox and Telegram credentials only through the
provider and GitHub Actions Secrets, including optional access-token fallback.
**Never paste tokens, passwords, API keys or private identifiers into chat,
issues, commits, dashboard settings or logs.** No AI keys in the repo.
Only the owner/lead controls authorized production restart/repair; only the
owner changes secrets. See [runbook](docs/RUNBOOK.md) for safe rotation and the
connection test, which sends an actual Telegram test message.

| Workflow | Purpose |
|---|---|
| `scan.yml`, `swing.yml` | Existing approved paper scan/daily swing producers |
| `watchdog.yml` | Existing operational notification and recovery dispatch; not a read-only test |
| `wake.yml` | Keep original Streamlit awake, not a data refresh |
| `dashboard-pages.yml` | Manual main-only paired deployment; automatic publishing disabled by lead |
| `backtest.yml` | Reviewed manual offline/historical study selector; provider data may be used |
| `test.yml` | Owner-authorized connection diagnostic; sends Telegram |
| `ci.yml`, `coverage.yml`, `types.yml` | Offline unit/lint, coverage and advisory typing |
| `next-dashboard-checks.yml` | Staging headless browser checks and artifacts |
| `master-weekly-research.yml` | Weekly offline walk-forward report |
| `master-operations-health.yml` | Read-only source/runner observations to separate staging operational health |
| `master-ledger-backup.yml` | Weekly allowlisted ledger backup in dedicated `paper-ledger-backups` branch |

Master-order workflows are proposed until reviewed and merged, and new
scheduled operations/backup runs have not been verified in production.
[Workflow audit](docs/WORKFLOW_AUDIT.md) documents scopes, timeouts and
concurrency; [runbook](docs/RUNBOOK.md) explains incident handling, backup
verification (audit only, never replay raw state), and rollback.

## Offline verification

From the repository root:

```sh
python -m pip install -r requirements.txt pytest pyflakes
python -m pytest -q
python -m pyflakes raking tests app.py scan_once.py swing_live.py pullback_alerts.py scan_guard.py
```

Use [coverage report](docs/COVERAGE.md) and exact-head CI artifacts for
verification. Browser checks at 360/768/1280 widths, both themes, and
Streamlit/static parity are staging evidence. The final WP-F
[hosted Chromium run](https://github.com/Raktechx/Raking-Trading-Dashboard/actions/runs/51527850618)
passed all six width/theme combinations with 502.5–638.1 ms local loopback
ready times and print/CSV/error checks. This is not proof of physical mobile
network load time or a successful live deployment.

Legacy backtests needing expired options/futures and OI can lack data without
the appropriate provider access. A price-only backtest without OI is not the
full strategy, and historical 0.10R cost deductions are proxies, not actual
costed premium returns. Same-candle stop/target assumptions and premium
approximations also limit inference. Keep legacy research separate from
costed paper outcomes and any future measured shadow trial.

See [changelog](CHANGELOG.md) and [master work order](MASTER_WORK_ORDER.md).
No final acceptance until independent review, approved switch, five actual
stable trading days and the stated evidence gates are met.

See [CHANGELOG](CHANGELOG.md) for actual staged test evidence and outstanding independent acceptance gates.

### Phase 2 stage (review only)

The separate `docs/next/` and Streamlit `next` page contain the Phase 2 trader research cockpit. Regenerate the paired public stage artifacts locally with `python -m raking.next_release`; `phase2_snapshot.json` is bound to the exact staging snapshot checksum and contains only derived public evidence. The public model renders offline; journal notes, paper what-if capital/risk, watchlists/rules, and saved views remain in the browser, never the repository. See [Phase 2 work order](MASTER_WORK_ORDER_PHASE2.md), [data dictionary](DATA_DICTIONARY.md), and [runbook](docs/RUNBOOK.md). No live route change or strategy promotion until independent review and Claude's authorized separate switch.
