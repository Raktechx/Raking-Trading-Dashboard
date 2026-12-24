# Changelog

## Master work order (24 December 2026) — proposed, not released

The [master order](MASTER_WORK_ORDER.md) and
[issue #118](https://github.com/Raktechx/Raking-Trading-Dashboard/issues/118)
authorize the following stacked implementation PRs. Counts below are observed
offline test results from the builder; PR links identify exact review scope.
Independent Muse review, Claude final approval/merge and the distinct
SWITCH LIVE DASHBOARD PR remain required. These entries do not announce a
production release, live strategy change, or final acceptance.

| Package | Implementation PR | Main changes | Builder verification |
|---|---|---|---|
| A Foundation | [#119](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/119) | Module/flow map; 202/203 public APIs typed/documented (protected original site builder untouched); advisory typing, coverage, unchanged config constants, cycle-health telemetry | 360 local tests; exact-head CI green |
| B Data reliability | [#120](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/120) | Bounded source retry, validators and quarantine, explicit stale diagnostics, NSE/BSE known session restrictions, snapshot integrity and previous-good recovery | 421 local tests; exact-head CI green |
| C Research | [#121](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/121) | Typed allowlisted signals and evidence, fixed-split option/swing studies, prospective preregistration/runner and promotion-review guard, weekly offline report | 473 local tests; exact-head CI green. No real prospective trial yet |
| D Paper ledger | [#122](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/122) | Reconciled modeled paper ledger, strict stage contract, scorecards, informational daily risk | 536 local tests; exact-head CI green |
| E Alerts | [#123](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/123) | Pure Telegram cards, durable attempt/outcome state, confirmed-send deduplication, retry cooldown and modeled daily close | 554 local tests; exact-head CI green. No actual test alerts sent by builder |
| F Next dashboard | [#124](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/124) | Shared staging model, static pair and separate Streamlit next, seven sections, responsive themes, safe export, parity/headless browser checks | 571 local tests before hosted print fix; 17 focused after fix; final exact head all seven CI green. Details below |
| G Operations | [#125](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/125) | Least-privilege workflow audit, safe input selection, informational >10m monitor, separate staging schema 2 health, runbook, weekly derived public backup | 609 local tests, coverage and lint, 14 workflow YAMLs checked; all seven exact CI green; production workflows unexecuted |
| A Acceptance supplement | [#126](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/126) | 76 test-only meaningful core regression cases | 685 offline tests; 85.04% line coverage; all four applicable CI green |
| C5 Supplemental price diagnostics | [#127](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/127) | Actual fixed archive OR/ATR and EMA price-only study, explicit missing holdout | 689 offline tests, lint, all seven exact-head CI green |
| F/C2 Supplemental recorded checklist | [#128](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/128) | Stage schema 3, 36 recorded index checklist ticks, new research table, 17 metrics/16 tables/4 charts matching both renderers | 698 offline tests; 85.21% line coverage, lint, all seven exact-head CI green |
| H Documentation | This PR | README, strategies, schema-complete data dictionary, changelog, master acceptance record | 701 final offline tests, 85.23% line coverage, lint; exact CI recorded in PR |

### Measurements and limitations

- G exact PR head `e410e52071e67e7e1e73f5a8a4e9166176c0fa34`:
  package line coverage 80.73%; costs 98.51%, strategy 90.91%, paper
  signal 93.56%, paper ledger 90.91%, live 56.38%. At that baseline the overall 85% target was not met. Supplemental #126 and #128 closed it: 85.21% overall (7,177/8,423 lines), live 90.34%, staging 98.17%, 297/298 public callables typed/documented (protected original site only). Coverage is not evidence of trading results or actual uptime.
- F exact current PR head `0dd35604cf4efdcacbcc527a21e45af790ca77a0`:
  initial hosted browser run before print fix measured loopback-ready
  376.6 ms (360 light), 385.8 ms (360 dark), 528.0 ms (768 light),
  518.5 ms (768 dark), and 381.2 ms (1280 light). It passed navigation,
  containment, sampled contrast and CSV up to a hidden-section print bug.
  The fix explicitly reveals sections/filtered rows during print and
  restores screen state. Final [hosted Chromium run](https://github.com/Raktechx/Raking-Trading-Dashboard/actions/runs/51527850618)
  passed: 360 light/dark 502.5/519.4 ms, 768 light/dark 506.8/638.1 ms,
  1280 light/dark 533.6/626.7 ms; print/filter restoration, CSV and error
  states passed. Screenshots artifact ID 17744251612. All seven final
  exact-head CI checks green. These measurements are local loopback
  benchmarks, not actual mobile network speed or a full accessibility audit. The supplemental v3 final [browser run](https://github.com/Raktechx/Raking-Trading-Dashboard/actions/runs/51529796159) also passed every check: 360 light/dark 602.1/477.7 ms, 768 493.9/614.5 ms, 1280 511.2/565.9 ms, all under the local one-second target. Screenshot artifact ID 17744263828.
- The validated WP-D/F source had 224 ledger rows: 210 closed, 13 open and
  one pending. The 203 option closures had modeled net, seven equity closes
  lacked verified dated equity costs. At the immutable WP-C base the
  recorded unblocked index cohort (11 closes) had modeled net ₹26,559.45
  and stock cohort (40 closes) ₹19,576.06; the separately modeled blocked
  index (5) and stock (147) counterfactuals were ₹9,006.39 and −₹82,229.72.
  All use the same-session paper premium model, dated option charges and
  0.5% adverse per-side slippage. These are descriptive dated outcomes,
  not actual executions, guaranteed returns, or promotion evidence.
- The committed preview source observation (24 Dec 2026, 05:45 UTC) was
  stale at build: no current live claim. The separate actual index observation at 05:40:31 UTC contains 36 known checks (6 met, 30 not met); 0.26/0.35/0.33 opening-range ATR ratios against the recorded 0.43 threshold. All stale. Missing full historical condition/attempt history,
  strategy ID, path, equity costs and workflow observations remain
  unavailable where absent. The prospective shadow journal cannot create
  historical observations or guarantee 10 real trading sessions; no
  variant is promoted.

### Safety, review and rollback

Original live page/entrypoint remain protected. This work adds no real
order or selling, and preserves paper sizing, trading thresholds and
eligible alert rules. Any rollback before switch is a reviewed revert of
the affected implementation PR, not a live route replacement. The post-switch
one-PR recovery and owner-only secret rotation procedures are in
[RUNBOOK.md](docs/RUNBOOK.md). The final gate requires the independently
verified stage, Claude approval of the switch, five genuinely observed stable
trading sessions, honest net and explainability/coverage evidence. Build
completion is not that acceptance.

## 2026-12-24 — Phase 2 staging (pending independent acceptance)

Added the owner-approved Phase 2 trader research cockpit: observed market context, signal workbench with modeled long option payoff, private browser-only risk sizing, trade journal, net analytics, watchlist and offline comparisons, recorded replay/sensitivity, trust and reconciliation, installable stage-only PWA, and prior-only shadow studies. All outputs are paper research; missing observations and thin samples stay explicit. No changes to original live entrypoints, scanner, sizing rules, Telegram eligibility, or strategy decisions. See MASTER_WORK_ORDER_PHASE2.md, AI_TASKS.md and docs/PHASE2_*.
