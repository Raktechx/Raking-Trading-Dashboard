# Data reliability (WP-B)

- Provider GETs retry only transient failures with bounded attempts/backoff and
  capped Retry-After; authentication and permanent failures remain explicit.
  No raw API response, URL or exception text is used in the new error messages.
- Candle validation refuses malformed/conflicting input, keeps legitimate sparse
  observations distinct from missing data, and never synthesizes a price.
  A missing exact option observation is not a fill. Data quality diagnostics
  are not a signal threshold or a performance claim.
- Calendar data is cached atomically with known/stale/unknown state. Known NSE
  and BSE closures restrict existing sessions; special windows only intersect
  the existing normal hours. No additional trading hours are enabled. A stale
  calendar can affirm an existing closure but cannot affirm an open market.
- The publisher maintains a validated previous-good snapshot before replacing
  current. Corrupt pointers are kept for diagnosis instead of overwritten.
  Staging can load the previous-good snapshot with unchanged ID/time and an
  explicit stale fallback reason. Original dashboard loader is unchanged.
- Per-source health can show the last known valid check when the current source
  is missing or failed, marking it stale. This is diagnostic fallback only;
  no stale candle is substituted into the live scanner. The optional source
  fallback adapter can serve a separately supplied validated cache to staged
  consumers; there is no additional authorized market-data provider.

Current scanner already isolates failures in individual instrument fetches.
The new reliability work does not change signal thresholds, order APIs,
paper quantity, Telegram rules or the original live dashboard entrypoint.
No live scan has been run as a test. Review the exact diff and mocks before
merging; rollback by reverting WP-B before the dashboard switch.

The request path has maximum attempt and backoff limits and a monotonic retry
budget (120 seconds ordinary, 100 seconds for the per-day instrument master).
The network library uses connect/read timeouts, not a hard end-to-end transfer
deadline; actual live latency remains to be verified by the five-day acceptance.
Valid sparse option observations are kept. Only exact, positive-volume marked
provider option observations can serve as an as-of strike price/OI read; later
absent/corrupt observations cannot erase earlier valid rows. A provider-wide
malformed response is unavailable rather than treated as an observed series.
C/D studies must report missing exit observations and cannot claim a fill
through gaps or promote a variant without evidence.
