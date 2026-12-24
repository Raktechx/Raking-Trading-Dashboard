# Phase 2 signal workbench (paper-only staging)

`build_workbench(snapshot)` consumes the complete validated staging snapshot. It
returns a mapping keyed by public signal ID, with signal and strategy provenance,
recorded grades/reasons/condition statuses, underlying and option levels and R
targets, contract/lot value, recorded cost estimates and ledger-modeled amounts,
timeline and payoff. Values/thresholds and numeric component scores are null
because the Phase 1 contract does not contain those fields. A boolean condition
is not reconstructed from narrative. Alert status/timing, actual generation time,
execution, and current option mark likewise are **not available**. Recorded signal
time is not a proof of delivery; blocked status/time are separate. An exit price
is never reused as a current quote. The original snapshot/ledger is untouched.

For a long call/put, gross hypothetical expiry P&L is
`(max(S-K,0)-premium)*lot` / `(max(K-S,0)-premium)*lot`.
Premium paid (premium × lot) is the defined contract premium-at-risk;
transaction costs may add to losses. The optional modeled net curve assumes
a closing sale at intrinsic, adverse slippage of 0.5% each side, and the
repository's existing date-aware option fee model on the contract expiry date
(both legs modeled on that date). It does not model actual exercise settlement,
exercise-specific tax, liquidity, or executable quotes. The break-even is solved
from the affine net function, and a negative/unattainable underlying break-even
is null. The net curve is not a ledger result, forecast, recommendation or
verified fill. Missing/invalid cost/contract inputs leave the affected fields null.

The workbench outputs numeric `points` (underlying, gross INR and modeled net
INR); `payoff_svg(payoff)` returns inline, offline SVG with no executable
elements or external resources. SVG has accessible alternative text and gross
dashed/net solid lines plus break-even marker. UI should offer the numeric
points and textual summary for accessibility. All values are public; use only
this projection rather than raw live signal records.
