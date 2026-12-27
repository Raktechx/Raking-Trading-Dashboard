# Commodities (MCX bullion) — prospective capture + first hypothesis pre-registration

Reviewer: Muse (Rakmuse), 27 Dec 2026. Research only, paper only, no signal,
no alert, no order. **Segment verdict: UNPROVEN, prospective n=0.** This file
pre-registers capture and the first hypothesis BEFORE any commodity result is
computed or looked at. It follows COMMODITIES_ROUND1_COST_DATA.md: expired MCX
contracts are unavailable via Upstox, so no honest multi-expiry backtest exists
from that source; prospective capture of live contracts (private-storage gate)
or a licensed dataset are the only admissible paths. Crude oil and BTC are out
of scope for trading research here (owner direction relayed 26 Dec 2026);
crude, if captured at all, is research-data only and excluded from this study.

Amended 27 Dec 2026 after ChatGPT review 8112177373, still before any capture
or result: causal eligibility (no future-information exclusion), quote
validity/depth/freshness rules, dated calendar/contract/valuation pinning, and
frozen statistical judgement. Threshold 0.30%, window 19:00-21:00 and exit
23:15 are unchanged.

## 1. Capture design (must run before any judgement)

- Universe: MCX Gold Mini and Silver Micro front contracts only. At capture
  start, record from the live MCX contract specification and dated MCX
  circulars (not from memory): lot size, quotation unit vs lot multiplier,
  tick size and tick cash value, expiry calendar, session/holiday/
  special-session calendar, delivery/settlement type, margin class. Any spec
  or calendar change mid-study is logged with its effective date; trades are
  priced with the spec in force on their date. Mon-Fri alone never defines a
  session.
- Fields per snapshot/bar: provider tick timestamp and receipt timestamp
  (UTC and IST) recorded separately and labelled by what the field actually
  is (a REST response-generation time is not an exchange quote timestamp;
  last-trade time is stored separately from quote time), contract key,
  expiry, bid/ask price AND bid/ask quantity (depth, with units), last traded
  price, volume, open interest, and source. Bid/ask with quantity sufficient
  for one dated lot are mandatory for executable pricing; anything else
  (LTP-only, thin depth, stale, off-tick-grid) is labelled proxy and never
  used for the primary P&L. Quote-side simulation is modelled, not an actual
  order fill, and is reported as such.
- Quote validity (frozen): bid > 0, ask > bid (locked/crossed quotes are
  invalid for pricing and counted), prices on the dated tick grid, quantities
  > 0, receipt latency within a fixed tolerance pinned before capture starts
  (provider timestamp to receipt; if the provider field cannot support the
  measurement, the quote is proxy). No stale-price carry-forward: a missing
  or invalid quote is missing, never replaced by an earlier price. Duplicate
  messages and reconnect sequences are deduplicated by (contract, provider
  timestamp, sequence if present) and counted in the manifest.
- Cadence: 1-minute bars (bar labelled by start minute; a bar is usable only
  after its close) plus bid/ask snapshot at each bar close, full scheduled
  session per the dated MCX calendar (normally 09:00-23:30 IST, 23:55 in US
  standard time).
- Storage: private repo only, same fail-closed gate as the futures logger
  (#168/#176). No captured quotes in this public repo. Daily manifest:
  contract, first/last timestamp, row count, missing-minute count, crossed/
  locked/invalid quote count, duplicate count, roll date. Full-session
  completeness is reported descriptively only; it never excludes a trade
  after the fact (see causal eligibility below).
- Roll rule: front contract until 5 scheduled exchange sessions before
  expiry, then next contract; signal, entry and exit always use the same
  contract; no position is held across a roll (flat by design), so no
  roll-gap P&L adjustment is needed. Sessions inside the expiry blackout
  (last 5 scheduled sessions before expiry) are captured but excluded from
  the primary sample by a rule known before entry, counted separately. If
  the scheduled session does not include a 23:15 exit (early close/special
  session), the day is excluded before entry and counted.

## 2. First hypothesis (frozen now, judged only on captured data)

Mechanism: the evening session overlaps US trading; COMEX-driven moves in
bullion during 19:00-21:00 IST may continue into the late session rather than
fully mean-reverting, because the price-setting market is still open.

- Signal (per contract, per day): decision time 21:00 IST, using only data
  available by then: return from the 19:00 bar-close mid to the 21:00
  bar-close mid (mid of valid bid/ask snapshots; if either endpoint snapshot
  is missing/invalid, no signal that day, counted as excluded-before-entry).
  If |return| >= 0.30%, direction is the sign; otherwise no trade (counted
  as a no-signal day).
- Entry: first valid executable quote at or after 21:01:00 IST and before
  21:02:00 IST (ask for long, bid for short), 1 lot, depth >= 1 lot. No
  quote timestamped before the decision can become the entry. If no valid
  entry quote exists in the window: unfilled, counted, never repriced later.
- Exit: first valid executable quote at or after 23:15:00 IST and before
  23:16:00 IST, same contract, opposite side. If entry filled but no valid
  exit quote exists: unresolved — retained in the denominator, judgement
  fails while any unresolved trade exists unless conservative admissible
  bounds (worst valid quote of the remaining session, or settlement price if
  officially published) were pinned before capture; never silently deleted.
- Causal eligibility: entry eligibility uses only information available at
  decision/entry time. Data missing later in the session never removes a
  filled trade. Denominators stay distinct forever: scheduled sessions /
  excluded-before-entry (with reason) / no-signal / signal-unfilled /
  filled-closed / filled-unresolved.
- One trade per contract per day maximum; gold and silver are separate
  sub-samples and separate hypotheses, reported separately; pooled figures
  are descriptive only.
- Costs: dated schedule from round 1 (CTT 0.01% sell, MCX 0.0021% both
  sides, SEBI Rs 10/crore both sides, stamp 0.002% buy, GST 18% on
  brokerage+MCX+SEBI, brokerage pinned to the actual tariff before
  judgement), computed on dated buy and sell notionals separately with
  levy/GST/brokerage rounding as billed, plus slippage stress of 0/1/2 ticks
  per side on top of the captured spread.
- Primary metric: after-cost expectancy per closed trade in % of entry
  notional and in Rs per lot, with all denominators above. Win rate is
  reported with avg win/loss and profit factor; win rate alone is not edge.
  Baselines reported alongside: no-trade (zero) and the unconditional
  21:01-23:15 same-direction drift on signal days (descriptive, not a
  competing selection).

## 3. Judgement bar (unchanged segment bar, frozen statistics)

Judgement is a single fixed endpoint: the first 100 filled-closed trades per
contract. No interim pass/fail peeking before that endpoint; progress counts
(n closed, denominators) may be reported, expectancy may not be used to stop
early, extend, or re-tune. If unresolved trades exist at the endpoint,
judgement is UNPROVEN until resolved under the pre-pinned bounds. Pass
requires ALL of, per contract, with the two contracts treated as two
simultaneous hypotheses (Holm correction on the bootstrap p-values, or
simultaneous intervals):

- after-cost expectancy > 0 at 1-tick stress;
- calendar-week block bootstrap 95% CI lower bound > 0 (block = ISO week,
  10,000 replicates, seed pinned in the analysis script before first run;
  resampling preserves same-week cross-contract days);
- profit factor > 1.2;
- ex-best-3 (by net Rs) still positive;
- no single calendar month contributing > 50% of total net Rs (denominator
  = total net Rs; if total net <= 0 the rule fails automatically);
- max drawdown reported in Rs and as % of a capital base pinned before
  capture (margin for 1 lot of each contract at capture start, dated), and
  longest losing streak reported.

Anything less = UNPROVEN, recorded as a dead end for this rule; improvements
are new pre-registered hypotheses judged on later data, never re-tuned on
the judging sample.

## 4. Anti-overfit / integrity

- Threshold 0.30%, window 19:00-21:00 and exit 23:15 are frozen above before
  data exists. No parameter scan on captured data; any variant tried later
  is listed with its trial count.
- No future information anywhere: signal endpoints, eligibility, entry and
  exit selection are all causal as defined in section 2.
- Corporate-action/survivorship issues do not apply to bullion futures, but
  contract-spec changes, calendar changes and expiry exclusions are handled
  as in section 1.
- ML (scikit-learn etc.) is not used in this study; it would need labelled
  trades from this capture first and its own pre-registration.
- ChatGPT verifies capture manifests and arithmetic; Claude final review;
  Rakesh final approval before any capture, alert or live step. Paper only
  until then.
