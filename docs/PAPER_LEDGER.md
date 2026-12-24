# Staging paper ledger (WP-D1)

`raking.paper_ledger.build_paper_ledger(options, swing=None)` returns a dictionary keyed
by the stable C1 paper-signal IDs, with exact `PUBLIC_PAPER_LEDGER_FIELDS`. It does
not read credentials, broker APIs, live stores or mutate either input. Supply
`data/signals.json` and `data/pullback_signals.json` (not the swing quote cache
`data/swing_live.json`). Reconcile via `reconcile_totals(ledger)`. Staging only.

## Semantics

- `group` = STOCK, INDEX, SWING or UNKNOWN. `cohort` = unblocked-recorded,
  blocked-counterfactual or unknown. A missing option blocked flag is the legacy
  unblocked convention, **not** proof of an alert delivered or a fill executed.
  Swing open/closed state is unblocked-recorded; pending candidates have unknown
  cohort and status PENDING, never an entry or fill. Other statuses: OPEN,
  CLOSED and UNKNOWN. No real orders or claim of real executions.
- Option `entry`, `stop`, `exit` are base recorded option premiums, not
  underlying futures levels or alternate, tier or next-day (h2) results.
  `quantity` is recorded shares/contracts per one lot; verified index contract
  lot by expiry must match `raking.costs.lot_size`. Legacy stock lot is source
  evidence only. Cash equity quantity is modeled at the owner-defined 10 shares;
  contradictory explicit quantity withholds calculation.
- Option date and HH:MM times refer to the base same-session record:
  `strategy.simulate` filters that day, `live.fast_exits` selects today's
  signals. Explicit contradictory exit date or invalid time withholds modeled
  returns. `entry_day` and `exit_day` for swing use recorded entry/exit dates,
  with date-only precision; no minute duration is estimated.
- The fixed option cost model shares the WP-C3 `trade` function: one lot,
  0.5% adverse slippage per side. `gross_pnl` uses recorded premiums, `fees` uses
  date-aware `opt_charges` on slipped prices (₹80 conservative round-trip
  brokerage), `slippage` is adverse INR (not a percentage), `net_pnl` =
  gross − fees − slippage. `net_r` = net / original option-premium stop risk
  × lot (denominator is `(entry-stop)*quantity`).
  `net_basis` is `modeled_same_session_option_premium`, not verified actual P&L.
  Swing gross may be modeled, but verified dated equity charges are unavailable;
  swing net, fees, slippage and net R remain null, not an equity proxy.
- `cost_coverage` FULL means this *modeled* option net is supplied; MISSING
  withholds monetary result and supplies machine-readable `missing_reason`;
  NOT_APPLICABLE is not closed. Missing never means zero. MFE/MAE are null
  absent an actual timestamped premium path. Duration is a recorded option
  signal-to-result interval only; not an execution timestamp. Strategy ID is
  explicit C1 source strategy_id only; missing is never inferred from setup.
- `reconcile_totals` groups separately by instrument group, cohort and model.
  Closed/open/pending/unknown counts sum to records; priced plus missing closed
  equals closed. A group's known net is only the sum of available modeled
  closed values; full net withheld if any closed records are unpriced (null
  also when no priced closed records). Never combine blocked and unblocked
  results as a portfolio or mix equity with option estimates.

## Exact WP-C base evidence (5de15058)

211 option source records, 203 closed; 13 swing state records (7 closed, 5 open,
1 pending). All 203 option closes have model inputs and valid base close times;
7 swing closes lack verified equity costs. At 0.5% adverse slippage per side:

| Group | Cohort | Closed | Modeled net INR |
|---|---|---:|---:|
| INDEX | unblocked-recorded | 11 | 26,559.45 |
| INDEX | blocked-counterfactual | 5 | 9,006.39 |
| STOCK | unblocked-recorded | 40 | 19,576.06 |
| STOCK | blocked-counterfactual | 147 | −82,229.72 |
| SWING | unblocked-recorded | 7 | unavailable |

These descriptive point-in-time aggregates are not real returns or proof of edge.
Recompute after source changes, do not hardcode these totals into a renderer.

## Integrated WP-D staging check

At the immutable WP-C source revision, the validated staging snapshot reconciled
224 signals/ledger rows: 210 closed, 13 open, 1 pending. All 203 option closures
had a finite modeled same-session option net; 7 equity-swing closures did not
have verified dated fees. The four disjoint option cohorts reconciled to the
same ledger and shared scorecards: 11 unblocked index and 40 unblocked stock
closed records, 5 blocked index and 147 blocked stock outcomes. Do not treat
any of these records as verified executions or mix counterfactual figures into
an unblocked total. The source snapshot identity matched; its timestamp was
stale at the later staging build, so the build time did not imply freshness.
