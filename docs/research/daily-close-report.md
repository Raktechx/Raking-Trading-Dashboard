# Daily close paper-record summary (WP-E3)

The existing scheduled close report keeps its one-per-day state and Friday
weekly report path. Its daily text now comes from the pure
`raking.daily_close.format_daily_close` function, using the D1 modeled ledger
and D4 daily risk projection. No individual signal alert, order logic, risk
gate, sizing, strategy rule, or weekly-report formula changes.

- Count explicitly dated option signals and blocked-reason categories;
  report undated/invalid records separately. Legacy unblocked-only input
  cannot establish total/blocked counts. Missing source is unavailable,
  while a valid empty source has zero known records.
- Show modeled net only for a complete dated closure cohort, using dated
  costs and the stated adverse slippage; partial/ambiguous outcome data
  never causes a subtotal to appear as a full result. Blocked
  counterfactuals and unblocked records are separate. A recorded R sum is
  labeled as descriptive source R, not net P&L or confirmed execution.
- Equity swing is a separate record/closure count; net unavailable because
  the verified equity cost model is not yet supplied. An unavailable
  swing source is not zero.
- Emit only fixed text labels and predefined blocked-reason categories;
  raw free-text reasons, identifiers, secrets, and exception strings
  are never sent. The text includes no application name or trading advice.
- Validation failure in one source does not create invented results for
  it. Formatting failures use a generic unavailable message without
  interrupting the scanner. Existing weekly reports are a separate path.

The formatter is callable offline with source dictionaries and a validated
exchange date. Tests exercise known empty, unavailable/malformed, partial
monetary coverage, legacy subset, separate blocked and equity cohorts, and
a simulated formatting failure. Testing the formatter must not call
Telegram transport or the live scanner.
