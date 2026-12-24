# P2-A: market context evidence and boundaries

`raking.phase2_market.build_market_context(root: Path, *, now: datetime)`
returns the staging-only read model. `now` must be timezone aware. Its
companion `validate_market_context(context, *, now=None)` rejects unknown
public fields, unsafe text, inconsistent status/metadata, nonfinite
numbers and impossible/future timestamps. A renderer may display stale
records, labeled as such; it must not restore a missing value from zero or
a newer wall clock. No network, broker API, scanner process, credentials,
order, rule changes or file writes occur.

## Public fields

| Field | Basis and meaning |
|---|---|
| `schema_version`, `checked_at` | Schema 1; projection time in UTC. Not quote time. |
| `indices[].symbol`, `source`, `observed_at`, `freshness`, `age_seconds` | NIFTY/BANKNIFTY/SENSEX, validated `data/live_state.json` chart, last closed 5-minute **futures** bar converted from IST to UTC; current only if bar age ≤15 minutes and recorded source/market checks support it; otherwise stale/unavailable. |
| `price`, `price_basis` | Last future chart close, not an index spot quote. |
| `change_pct`, `change_basis` | Percentage change from the recorded session opening future price. Requires continuous chart from the first regular bar; official previous-close/spot change is not retained and is not claimed. |
| `vwap`, `vwap_position`, `ema20`, `ema50`, `trend` | Recorded latest futures VWAP and EMAs. Position above/below/at VWAP; bullish if above and EMA20>EMA50, bearish mirror, else mixed; null when required source values absent. This is the simple recorded alignment descriptor, not the full signal filter. |
| `or_high`, `or_low`, `or_width_atr` | First three complete regular 5-minute bars ending 09:20/25/30 IST. Width/ATR ratio only when matching recorded index check exists at the same last-bar time; ratio from existing scanner, not reverse-derived ATR. |
| `atr`, `atr_basis` | Simple mean of the 14 true ranges from the last 15 contiguous recorded closed 5-minute futures bars. This labeled chart diagnostic is not the live scanner's warm-start EWM ATR or daily ATR. |
| `day_high`, `day_low` | Observed session high/low **through the last closed bar**, only if the record begins 09:20 with contiguous regular bars. A gap withholds these and change-from-open; malformed/duplicate/future bars reject the series. |
| `breadth.source`, `observed_at`, `freshness`, `observed_count`, `candidates` | The retained filtered `live_state.top_stocks` subset only. Each row has symbol, CE/PE direction label, recorded last price and day change percent from the existing stock ranker. Empty set does not prove no opportunities; no full stock quote universe retained. |
| `breadth.universe_count`, `universe_basis`, `universe_day` | Count of valid symbol OR records from `data/stock_orb.json` and their session date. This is only an OR-cache coverage count, not a complete eligible scan universe; not used as breadth denominator. Instrument keys are discarded. |
| `breadth.advancers`, `decliners`, `unchanged`, `reason` | Null; retained candidate subset is selected on breakout/VWAP and cannot represent the advance/decline distribution of the full universe. |
| `sectors.status`, `reason`, `rows` | Unavailable; there is no retained trustworthy sector mapping paired with complete scan-universe quotes. No synthetic sector strength. |
| `events.expiry`, `expiry_status` | Distinct current/future index contract expiry dates explicitly present in recorded INDEX option signal records, using latest valid record creation time. Fields symbol/date/observed_at/source/cycle; cycle null unless independently evidenced (current source has no weekly/monthly label). Not a full expiry calendar, no extrapolating weekdays. |
| `events.holiday`, `holiday_status` | Optional B3 year-matched `data/cache/holidays.json` retained cache; known NSE/BSE closure/special-session records, date/exchange/kind/source/observed_at (cache date, date precision). Excludes settlement-only holidays. Stale cache explicitly stale; missing cache unavailable; no fetch or invented weekends/holiday events. |
| `events.result`, `result_status` | Empty with unavailable status; no retained result/earnings calendar. |
| `vix.value`, `observed_at`, `source`, `freshness`, `age_seconds`, `reason` | Latest unambiguous positive `vix_at` in a dated existing index signal record, using recorded creation time, not provider quote time. Always **historical**, never current; unavailable if no valid dated observation or latest conflicting values. |

Values are strictly allowlisted even though raw local files may contain
additional instrument identifiers, diagnostics, records or sensitive
fields. Source text is not echoed. Files are size bounded; malformed JSON
or duplicate JSON keys produce missing evidence. Datetimes in existing
producer files are parsed as IST only for their documented timestamp
format. Rendering a preview later must apply current view-time freshness
to the recorded timestamp independently; the snapshot check timestamp is
not evidence of fresh prices.

## Actual source audit at base 6e5f7a55

At the explicit evaluation clock 2026-12-24 13:00 IST, all three stored
future charts had closed bars through 12:55 IST (44 each). NIFTY 25,360
(-0.4514% from session open), BANKNIFTY 63,150 (+0.0983%), SENSEX 82,500
(-0.3849%). This is historical repository evidence, not a claim about
current markets. There are 218 valid symbol OR-cache records and no
retained stock candidate quotes at that scan; no full-universe breadth,
sector map or result calendar. Latest dated signal VIX was 13.1 recorded
09:50:23 IST, not a streaming quote. Four index contract expiries were
recorded (SENSEX Dec 24, NIFTY/BANKNIFTY Dec 29, SENSEX Dec 31), with no
cycle labels or full calendar coverage. No B3 cached file was present in
that checkout.

Tests cover exact projection, ordered bars and price alignment, 15-minute
freshness boundary, gaps and malformed/future data, stale and missing
calendar, null breadth/sector/result values, recorded-only expiry and VIX,
strict public schema and real repository data. All output is informational
staging display only; see [Phase-2 order](../MASTER_WORK_ORDER_PHASE2.md).
