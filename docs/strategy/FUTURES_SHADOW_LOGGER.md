# Futures shadow logger — #167 (research only)

This is a prospective collection and modeled-paper lifecycle, not a trading
strategy release or evidence of profit. #166 was a rejected underlying-proxy
study. Nothing here changes options/swing rules, order execution, sizing,
Telegram, dashboards, or existing scanner decisions.

## Storage gate and first run

**The current GitHub repository is public. The logger is disabled there.**
[Upstox's API usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/)
permits long-term storage and paper research for the account holder's own
private use, not redistribution of raw market data or displaying it to other
users. Do not make a public archive or upload it as a public Actions artifact.
A private, owner-only destination (or a provider-authorized alternative) is
required before enabling collection. Changing repository visibility is an
owner decision and is not part of this PR. The workflow checks repository
privacy before collection and again before publication. The standalone CLI
also requires explicit confirmation of owner-private storage.

Once that prerequisite is met, the existing scan workflow invokes the
isolated logger in its out-of-market branch after 20:30 IST on weekdays,
following the scheduled swing runs. No new secrets, permissions, schedules,
credentials, or alert APIs are introduced. It strips the Telegram and
GitHub token environment variables from the capture subprocess. Existing
Upstox Analytics/access credentials are used through read-only methods.
A hard 480-second timeout, 300-second request-start budget, and 0.16-second
minimum request spacing keep after-close work bounded; a failed capture is
a warning, not a scan failure. A private-store daily status prevents repeated
collection on runner restarts. Actual hosted availability and entitlement
are not verified by unit tests.

## Files (all private; created on first eligible capture)

- `data/futures_daily.csv.gz`: one record per date and instrument key,
  dated contract identity, exchange, lot, expiry, OHLC, volume, OI,
  independently observed underlying close and close-basis, source and role.
  Only NSE F&O equities with today's actual Strong swing signal, plus
  the exact contracts needed by pending/open shadow positions. On signal
  expiry day choose the next unexpired contract for the prospective entry.
  No index, unrelated stock or option capture. No hardcoded expiry weekday, lot, synthetic continuous price
  or expired-instrument subscription. The current day's actual candle uses
  [V3 Intraday daily](https://upstox.com/developer/api-documentation/v3/get-intra-day-candle-data/)
  (not the historical endpoint); historical daily bars are only warmup.
  Wrong-date, malformed, conflicting and non-traded candles are excluded.
  A zero OI from the existing decoder cannot be distinguished from omitted
  OI and is deliberately blank. Same-day basis is blank without observed
  spot; no spot price is used as a futures fill. Data capture takes priority
  over warmup. Gzip is deterministic, first observation immutable, with
  conflict rejection and exact-date deduplication.
- `data/futures_shadow.csv.gz`: one row per frozen signal/variant, with
  signal date and contract, direction, stop/hold, actual entry
  contract/expiry/lot, modeled price/close, gross, slippage, charges, net,
  and explicit pending/open/closed/unpriced status. Rows are updated only
  as new prospective sessions arrive. No synthetic or proxy fill.
- `data/futures_shadow_status.json`: last attempted date, exchange calendar
  evidence, expected/listed and captured contract counts, missing evidence
  and quality diagnostics, counts by lifecycle state, priced net closes.
  A partial/unknown market read cannot be treated as a successful complete
  scan. A missing swing source is marked rather than interpreted as zero
  signals. No historical backfill of previously unobserved trades.

## One frozen stock candidate (no tuning or promotion)

Claude decision #167 comment 8095309652 supersedes all earlier variants:
use only the existing live Strong swing signal (recorded RSI2 < 2),
where a listed NSE stock future exists. Long only, one actual contract
lot, enter at the next calendar-confirmed session open, stop 2×ATR14
below entry, exit at the close of session 10 (entry counts as day 1)
unless stop or pre-expiry close occurs sooner. **No target, new signal
algorithm, 5× target filter, short side, breakout, or index candidate.**
The existing swing engine still produces every signal; this logger
reads its current-day source without modifying it. Identify by source
date and symbol and deduplicate pending/open/closed snapshots.

ATR is computed at signal time from the selected futures contract's
current daily candle and 14 or more contiguous prior observed bars
matched to the underlying sessions; cross-contract substitutions and
synthetic prices are prohibited. Missing contract bar/ATR creates an
explicit unpriced intent for an otherwise confirmed listed future.
Non-F&O or unresolved master records are counted as unavailable. Keep
the selected signal contract pinned at entry; do not enter a different
one merely because it becomes the nearest contract. After entry,
collect its actual daily open/high/low/close/volume/OI through exit.
If the next or intervening exchange session or exact contract bar is
missing, mark unpriced; no delayed or invented fills. No stock
expiry-day entries: a calendar-confirmed final session before physical
expiry closes at that day's actual close. Surviving stock positions
without pre-expiry evidence are unpriced. No synthetic roll/settlement.

Gap-through stop uses actual daily open if below stop; otherwise a
touched stop is modeled at stop price, then conservative adverse
slippage. NSE priced closes use 0.05% adverse slippage each leg and
existing dated `fut_charges_detail` with STT on actual exit (sell) day
and dated master lot. Charges and net are **modeled paper values** using
observed prices, not broker execution. Any obsolete source rows from a
previous schema-compatible prototype remain explicitly superseded;
no new positions opened from them. No raw data in the public repo.

Claude's #169 and Muse's #170 use different proxy rules and neither
passes the positive confidence lower-bound gate. No strategy is
promoted. A minimum 20 priced shadow closes and positive conservative
net lower bound on actual contract data remain necessary; Claude decides
after Muse independently verifies. No real orders or alerts.

## Verification & operation

Run offline with synthetic fixtures:

`python -m pytest -q tests/test_futures_shadow.py`

`python -m pyflakes raking tests app.py scan_once.py swing_live.py pullback_alerts.py scan_guard.py`

The synthetic clock, instrument master, data client and source snapshots
exercise capture, deduplication, pinned contract and physical-expiry guard, one Strong-only candidate, pending
next-open entry, gaps, stop-first ambiguity, short costs, BSE unavailable
net, invalid OHLC/OI, closed calendar, and the shell isolation. Nothing
calls actual Upstox or dispatches the workflow during tests. On a private
authorized environment, CLI output is staged away from the input data:

`python -m raking.futures_shadow --private-storage-confirmed --output-dir /path/to/private/staging`

Validate first live capture after review: exact market dates/keys against
the provider, expected vs captured counts by exchange, missing OI/basis,
all Strong source intents and next-session transitions. Verify no new raw data
appears in the public repo. Do not interpret absent source data as zero or
claim promotion from proxy results. One-step rollback of the scheduling
addition does not need to delete any privately recorded research data.
