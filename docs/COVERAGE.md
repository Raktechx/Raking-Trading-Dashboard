# Coverage (WP-A3)

The separate offline coverage workflow runs the entire unit suite with branch
coverage, uploads JSON/XML/HTML reports, and publishes a line/branch summary.
The original unit-test and lint check remains unchanged. No live scan, broker
request or Telegram alert is invoked by these checks.

The isolated WP-A3 baseline on d2db4aa was 324 tests, 74.82% package line
coverage. With 26 added regression tests the isolated result was 350 tests,
75.38% line / 66.65% branch / 73.08% combined, with four pre-existing
multiprocessing warnings. Core module line coverage: costs 98.46%, strategy
91.10%, observation ledger 98.04%, contracts 92.54%, store 86.67%.
Data (81.70%), snapshot (76.69%), and live (47.87%) still need further
coverage; overall 85% is not achieved. The planned paper ledger is WP-D, not
the existing research observation ledger; add reconciliation and coverage
tests when it exists. WP-B/C/D should improve their modules directly.
The target is visible rather than used to silently weaken an existing gate.

WP-B integrated coverage run before the final focused request-budget regression:
420 tests passed, package 77.58% line / 67.19% branch. Costs 98.51%,
strategy 91.25%, store 86.75%, observation ledger 98.04%, holiday calendar
82.42%, candle validator 83.19%. Coverage remains a quality target, not
evidence of live latency or trading profitability.

WP-C integrated coverage before the final weekly-window regression: 472 tests
passed, package 78.43% line / 69.89% branch. New study and shadow modules
have focused tests; additional ledger and staging coverage follow in D/F.

## Final acceptance follow-up (test-only, 24 Dec 2026)

An isolated, credential-cleared and external-socket-blocked full run against
the G baseline plus 76 meaningful regression cases passed **685 tests**.
Measured aggregate line coverage: 6,927 / 8,146 = **85.04%**; combined
line/branch coverage display 83%. Results include live 90.34%, costs 98.51%,
strategy 91.19%, paper signals 93.56%, paper ledger 90.91%, store 86.75%,
staging contract 98.53%, operations 93.81%, backup 93.66%. These tests
mock all broker/alert calls, exercise real recovery and validation logic
and use temporary stores; they do not claim production scan stability.
Coverage may change when further staged modules are added; the final head
report, not rounded combined coverage, governs independent verification.

After supplementary actual index evidence and spot-price diagnostics (#127–128), full offline run passed **698 tests**: aggregate line coverage **85.21%** (7,177/8,423); live 90.34%, staging 98.17%, new index projection 86.55%, quiet study 92.44%. 297/298 public signatures typed/documented, with protected legacy site builder remaining. Final H adds three executable schema completeness checks without changing production code: **701 tests passed**, 85.23% aggregate line coverage, lint clean.
