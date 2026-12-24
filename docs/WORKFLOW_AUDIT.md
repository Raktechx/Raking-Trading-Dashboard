# Workflow audit (WP-G1)

Scope: the 12 committed workflows at the WP-F baseline. This is a static,
offline review; no scheduled job, API call, Telegram message, Pages deployment,
token rotation or workflow dispatch was performed. The new staging dashboard
does not change the original live scan or its triggers.

| Workflow | Effective repository token scopes | Concurrency | Timeout (min) | Audit action |
| --- | --- | --- | ---: | --- |
| backtest | contents write | per ref; keep running job | 180 | validate manual selector before market tokens; environment instead of expression substitution |
| ci | contents read | per ref; supersede obsolete checks | 15 | explicit read scope; no persisted checkout credential; workflow paths included in push CI |
| coverage | contents read | per ref; supersede | 15 | concurrency, existing credential isolation retained |
| dashboard-pages | contents read, pages write, id-token write | single; keep running job | 10 | unchanged, manual main-only deployment; lead disabled automatic publishing |
| master-weekly-research | contents write | single; keep running job | 15 | unchanged, main-only normal fast-forward report commit |
| next-dashboard-checks | contents read | per ref; supersede | 15 | unchanged; offline stage/browser checks only |
| scan | contents write, actions write | single; keep running job | 355 | unchanged; self-chain and bot commit requirements |
| swing | contents write | single; keep running job | 60 | unchanged; existing paper signal/log commit |
| test | contents read | single; keep running job | 8 | main-only connection test; no persisted checkout credential; fixed safe error label |
| types | contents read | per ref; supersede | 10 | concurrency, existing credential isolation retained |
| wake | none | single; keep running job | 10 | no checkout/API/token use, no repo scope; browser runner pinned to 24.04 |
| watchdog | contents read, actions write | single; keep running job | 5 | main-only, no persisted checkout credential; explicit GH_TOKEN for dispatch |

The additional G2 operations-health workflow uses contents write/actions read, 5-minute timeout and its own non-cancelling group; G4 weekly public ledger backup uses contents write, 12-minute timeout and a separate non-cancelling group (writes only the dedicated backup branch). Both run only on main after approval, require no broker or Telegram secrets, and are unexecuted in production.

All groups have explicit cancellation policy. GitHub Actions concurrency
permits at most one pending run per group; a newer pending run may supersede
an older pending run even with cancellation disabled. Running operational
jobs are not interrupted by these settings. Separate groups do not guarantee
cross-workflow serialization of shared Git state.

## Security corrections and exceptions

- The previous direct expression splice into the backtest Bash program was a
  shell injection risk. The manual selector now flows through `STUDY_NAME`
  and is passed as a quoted argument. Only the documented numeric modes 1/2,
  named 2024/research/stocks/swing modes and existing regular root-level
  `run_<ASCII identifier>_research.py` files are accepted. Unknown names,
  path traversal, flags, shell operators, symlinks and unsupported year
  values are rejected without echoing the input. Arbitrary floating-point
  year arguments remain possible for local scripts but are not supported
  by the manual workflow (its documented registry mapping only covers 1/2).
- Write access and persisted checkout credentials are retained in producer
  workflows that must commit paper records/research reports. The scan's
  actions-write token is required for self-chaining. Watchdog actions-write
  is required for scanner dispatch; its checkout credential is not needed.
  Pages permissions are required for the existing *manual* deployment.
- No workflow prints raw secret expressions, enables shell tracing, or
  passes a raw secret into inline executable source. Market and Telegram
  secrets are referenced only as step environment variables. Provider
  exceptions, reports, and third-party dependency behavior still need
  ongoing review; GitHub masking is not a substitute for careful log
  handling. Do not upload raw debugging environments.
- Existing branch-selectable backtest report runs remain available for
  reviewed research branches, and live scan/swing manual triggers remain
  unchanged. Restrict access to repository writers and only dispatch
  credential-bearing workflows from reviewed refs. A main-only job guard is
  a defense in a trusted workflow, not protection against a malicious
  contributor who can change workflow code. Review rules for workflow files,
  branch protections and secret visibility require owner/admin verification.
- Third-party actions retain existing major-version tags for compatibility.
  Full commit-SHA pinning and automated dependency updates are recommended
  after recording and checking each exact action revision. No unverified
  hashes were introduced. Runtime dependencies were not changed here.
- Scan/swing use existing rebase/push behavior; the scan still stages
  broad existing data paths and its self-chain must not be cancelled.
  Narrowing writes or changing conflict resolution needs a separate producer
  contract review; do not silently change that behavior under the audit.

## Verification and rollback

`pytest -q tests/test_workflow_security.py tests/test_run_registry.py`
executes the selector with every tracked named research mode and malformed
inputs (no market data or alerts), and checks key workflow controls.
Run the full offline test suite plus CI on the PR. Check the workflow
diff against the baseline before review: no original live trigger, scanner
script, strategy formula, bot output or Pages automation should change.
Actual hosted workflow-run verification is pending authorized merge and
owner review; do not dispatch the connection test or scanner as part of
this offline audit.

If a new group or permission blocks an authorized operation, inspect its
GitHub Actions run without logging credentials. Restore only the affected
workflow change via a reviewed revert PR, not a forced push. Keep existing
scan/swing concurrency and write scopes intact; never restore the unsafe
direct input expression. For backtest selector compatibility, add reviewed
explicit selector support and tests rather than disabling validation.
