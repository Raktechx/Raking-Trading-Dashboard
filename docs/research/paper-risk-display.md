# Paper risk display contract (WP-D4)

The staged dashboard may call `daily_risk(paper_ledger, market_date,
options_available=..., equity_available=...)` in `raking/paper_risk.py`.
It reads only the D1 model, computes no signal, has no cap or risk gate, and
never sends alerts. The date is the validated snapshot's exchange date,
not the dashboard viewer's current date, UTC date, or host wall clock.

## What counts

- Records on day use the explicit signal/record `day`. Modeled entries
  counted separately require positive recorded entry price, `entry_day`,
  and OPEN/CLOSED model status. Pending candidates are not counted as
  fills. Neither count claims a confirmed order or delivery.
- Dated closures use `exit_day`, not signal date, and realized modeled
  daily P&L sums only these records. Daily loss is the nonnegative
  magnitude of negative daily modeled net: max(0, -net). No live loss
  limit, sizing change, throttle, or trade-count cap is applied.
- Model output stays separate by unblocked options, blocked option
  counterfactuals, unblocked swing equity, blocked swing counterfactuals,
  and unknown groups/cohorts. No total combines these. Unknown grouping
  never has an inferred monetary total.
- Option net requires finite recorded net, fees and adverse modeled
  slippage, FULL cost coverage and `modeled_same_session_option_premium`
  basis. It is a same-session paper estimate, not execution P&L. Equity
  costs are not yet verified, so swing monetary amounts remain
  unavailable when there are actual dated closures. A validated empty
  cohort can report zero closure loss.
- Display missing signal/entry date counts, unknown/contradictory status,
  missing or invalid exit date counts, and missing dated net count.
  A partially valued day must not be summed as if complete. Dated count
  is a count of known dated records only; undated counts remain alongside.
  No source/invalid market date produces nulls, never zero.

Supply explicit option and equity source availability from the validated
staging snapshot. In the absence of equity availability metadata and
equity rows, the helper returns unavailable equity, not empty equity.

## D/F integration and honest gaps

| Situation | Presentation |
| --- | --- |
| Valid dated, empty modeled cohort | Zero known records/closures; zero modeled loss for attributable empty closure cohort. |
| Source missing or market date invalid | Unavailable, not zero. |
| Some closed records lack cost/exit evidence | Show known counts and missing coverage; monetary total unavailable. |
| Explicit strategy ID absent | Show Unknown / Unavailable strategy ID; group or rules version is not a substitute for a strategy identity. The cohort totals are not per-strategy results. |
| No genuine prospective shadow session reports | Shadow study not observed / insufficient prospective evidence. Never display zero returns, infer a win rate or claim promotion-ready. |
| Partial prospective coverage | Show observed sessions/closed evidence and missing coverage from shadow review output; do not count absent sources as zero-trade days. |

The stage must consume validated, allowlisted projections. Do not expose
private market artifacts or shadow journal files directly; a later
reviewed contract may project an independently verified aggregate. Any
promotion is a separate human review decision. See
[shadow protocol](shadow-protocol.md) for the preregistration and evidence
requirements. The informational risk panel must not call the live scanner,
decision logic, order API, notification path, or a risk-limit setter.
