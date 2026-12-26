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
  NIFTY/BANKNIFTY/SENSEX and each listed NSE F&O equity's nearest unexpired
  future; include the next listed contract on actual expiry day when
  available. No hardcoded expiry weekday, lot, synthetic continuous price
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
  signal date and contract, direction, stop/target/hold, actual entry
  contract/expiry/lot, modeled price/close, gross, slippage, charges, net,
  and explicit pending/open/closed/unpriced status. Rows are updated only
  as new prospective sessions arrive. No synthetic or proxy fill.
- `data/futures_shadow_status.json`: last attempted date, exchange calendar
  evidence, expected/listed and captured contract counts, missing evidence
  and quality diagnostics, counts by lifecycle state, priced net closes.
  A partial/unknown market read cannot be treated as a successful complete
  scan. A missing swing source is marked rather than interpreted as zero
  signals. No historical backfill of previously unobserved trades.

## Frozen stock candidates (no tuning or promotion)

Claude's later strategy decision on #165 (comment 8095214114, 26 Dec)
supersedes index shadow positions: prioritize stock-futures capture and
research; index futures daily observations are reference only. Stock
holds are 3/5/10 sessions and stops capped at 2× actual contract ATR.
The projected 5× transaction-cost gate is logged, not enforced, so
future reports can compare filtered and unfiltered results.

Stock A/B/C reuse the #166 causal RSI2 pullback (A), 20-session close
breakout (B), and EMA20/50 direction filter on A/B (+C). Same-contract prior
bars must match at least 50 underlying-observed sessions before today's
closed bar (up to 60 observations total; not exchange-certified coverage).
No synthetic warmup or adjustment across rolls. All 3/5/10-session holds
use a 2×ATR14 initial stop, no profit target, one lot. Each daily candidate,
symbol and hold may have just one pending/open position. Missing warmup
is a diagnostic, not a negative signal.

The source-aligned variants are predeclared comparisons (not optimized):

| Source | Variant | Stop scale | Target | Max sessions |
|---|---|---:|---|---:|
| Qualified live stock option Breakout | base_3d | 1× | Original R | 3 |
| Same | tight_5d | 0.75× | 2R | 5 |
| Same | wide_10d | 1.25× | 3R | 10 |
| Strong stock swing RSI2 (<2), listed F&O only | base_10d | 1× | Original R | 10 |
| Same | tight_3d | 0.5× | 1R | 3 |
| Same | wide_5d | 1.25× | 2R | 5 |

The source option record must be unblocked, marked Breakout, have its
recorded future identity match today's contract, and give valid direction,
time, risk and target. CE -> long and PE -> short **only in the paper
logger**. The swing source must have today's `last_bar`, a Strong RSI2
signal and known listed future. Convert its equity stop percentage to
futures points using the observed signal-day futures close. No options
premium is used to calculate a futures fill. Original source IDs and
variants are separate from the daily A/B/C families. Source variants
need at least 15 contiguous underlying-observed futures bars for ATR
and cap each stop at 2×ATR. Signal-close projected round-trip friction
includes adverse 0.05% each leg, dated fees, actual lot and direction;
log target/cost ratio and whether >=5 without dropping failed rows.
Daily A/B/+C has no fixed target, so this ratio remains unavailable.

Every signal is recorded at today's close; enter only at the **next observed,
calendar-confirmed session open**, with the then-listed near contract.
This does not claim a same-day intraday execution of the source signals.
A missing intervening session, missing exact contract, changed lot, or
missing next open becomes unpriced. Hold the actual entry contract (never
substitute another). Stop/target checks use daily high/low: gap-through-stop
exits at open; if both levels touch, stop first; otherwise exit at target,
stop, time close, or calendar-confirmed final session before stock expiry,
whichever occurs first. No stock expiry-day entries; a surviving stock
position without pre-expiry exit evidence is unpriced instead of assuming
physical settlement. No synthetic roll; on expiry capture next leg for a
separately reviewed roll study. No execution or position is sent outside the private ledger.

NSE priced closes use modeled 0.05% adverse slippage each leg and existing
`fut_charges_detail`, with STT dated to the sell leg and actual lot. BSE
futures exchange-rate evidence is not established by that helper; gross
and slippage are recorded but charges/net are blank. Do not pool those
with priced NSE net results or count them towards promotion. A priced
close count is not approval: minimum 20 priced shadow closes and positive
conservative net lower bound are still the gate; only Claude can decide
with independent Muse verification, sufficient evidence and no live
changes without separate authorization.

## Verification & operation

Run offline with synthetic fixtures:

`python -m pytest -q tests/test_futures_shadow.py`

`python -m pyflakes raking tests app.py scan_once.py swing_live.py pullback_alerts.py scan_guard.py`

The synthetic clock, instrument master, data client and source snapshots
exercise capture, deduplication, expiry legs and physical-expiry guard, candidate and cost-filter variants, pending
next-open entry, gaps, stop-first ambiguity, short costs, BSE unavailable
net, invalid OHLC/OI, closed calendar, and the shell isolation. Nothing
calls actual Upstox or dispatches the workflow during tests. On a private
authorized environment, CLI output is staged away from the input data:

`python -m raking.futures_shadow --private-storage-confirmed --output-dir /path/to/private/staging`

Validate first live capture after review: exact market dates/keys against
the provider, expected vs captured counts by exchange, missing OI/basis,
all source variants and next-session transitions. Verify no new raw data
appears in the public repo. Do not interpret absent source data as zero or
claim promotion from proxy results. One-step rollback of the scheduling
addition does not need to delete any privately recorded research data.
