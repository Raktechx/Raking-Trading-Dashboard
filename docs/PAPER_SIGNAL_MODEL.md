# Unified paper-signal projection (staging, WP-C1/C2)

`raking.paper_signal` converts explicitly provided source records to immutable
`PaperSignal` values and a deterministic, JSON-native allowlist projection.
It is deliberately not called by the original scanner, live snapshot producer,
or dashboard. The next contract integration is a separate work package. No
trading threshold, alert rule, live entry/exit logic or existing contract changed.

| Field group | Meaning |
| --- | --- |
| Identity | Recorded option ID (mapping key must agree); swing identity from its existing signal date and symbol. |
| Instrument | Options CE/PE buy only; equity swing LONG distinctly, no option lot assigned to equity. |
| Strategy | Explicit recorded strategy ID/name only. The recorded setup, group and rules version stay separate; they are not strategy IDs. |
| Timestamp | Recorded option candle close minute with the scanner's IST convention; date-only when minute absent or for swing. No invented midnight/creation timestamp. |
| Prices | Existing underlying futures entry/stop/target levels, separately from existing option premium levels. Swing distinguishes recorded entry from pending limit. Values are record levels, not confirmations of fills. |
| Sizing | Recorded option lot size or recorded equity quantity; missing stays null. Never fills missing quantity from current defaults. |
| Grade and score | Exact recorded grade (including historical D or unfamiliar labels), numeric score in 0–100 or unavailable. Neither recomputed from today's thresholds. |
| Conditions | A check recorded on the same signal with explicit true, false or null maps to met, failed or unknown. The availability flag distinguishes missing evidence from an explicitly empty check mapping. Narrative reasons, supportive/adverse score notes, and recorded block status remain separate; a current market checklist is **not** copied to an older signal. |
| Costs | A modeled estimate from the existing date-aware `raking.costs.opt_charges` only when a closed option record has both recorded premiums, lot, and explicit same-day exit date. Uses the current helper's documented conservative default brokerage. Not an execution claim or ledger P&L. Missing input, cross-date cost model, equity costs or unsupported fee schedule yields null with reason. |

The source store's raw instrument keys, alert identifiers, broker fields and
arbitrary unknown fields are never serialized. Text values are bounded and
secret-like values rejected without echoing raw text. The serializer emits
only fields in `PUBLIC_PAPER_SIGNAL_FIELDS`. No I/O is performed; callers supply
records from an authorized source, and the future snapshot integration must
validate this extension before public release.

At the WP-C1/C2 input baseline, legacy option records did not expose explicit
strategy IDs, recorded boolean condition maps or explicit exit dates. Their
narrative reason and score-note evidence is retained as such, while exact
condition outcomes, strategy identity and cost estimates are unavailable
rather than inferred. Work packages C7/D2 and subsequent producer review must
capture source evidence for future records before displaying those fields
as measured or complete. This does not imply historic profitability or
changes to the live scanner.

New option records can now carry explicit source strategy ID/name and the exact
already-evaluated signal-candle checks (including unknown when OI was
skipped). Newly generated swing candidates record the actual candidate-mask,
busy-symbol, ATR, sanity and Strong RSI2 classification evidence. These
additive metadata fields are emitted only after existing conditions are met;
they do not change entry, exit, sizing, strategy thresholds, Telegram gating,
or any decision. Historical records without those fields remain unknown.
The staging signal also carries the recorded option contract label, expiry and
strike where supplied, never an API instrument key.
