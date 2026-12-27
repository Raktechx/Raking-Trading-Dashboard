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

## 1. Capture design (must run before any judgement)

- Universe: MCX Gold Mini and Silver Micro front contracts only. At capture
  start, record from the live MCX contract specification (not from memory):
  lot size, tick size/value, expiry calendar, trading hours, delivery/
  settlement type, and margin class. Any spec change mid-study is logged with
  its effective date; trades are priced with the spec in force on their date.
- Fields per snapshot/bar: exchange timestamp (IST), contract key, expiry,
  bid, ask, last traded price, volume, open interest, and source. Bid/ask are
  mandatory for executable pricing; LTP-only rows are labelled proxy and never
  used for the primary P&L.
- Cadence: 1-minute bars plus bid/ask snapshot at each bar close, full session
  09:00-23:30 IST (23:55 in US standard time), Mon-Fri exchange days.
- Storage: private repo only, same fail-closed gate as the futures logger
  (#168/#176). No captured quotes in this public repo. Daily manifest:
  contract, first/last timestamp, row count, missing-minute count, crossed/
  locked quote count, roll date. A day with >5% missing minutes in the
  19:00-23:30 window is excluded from judgement and counted in the denominator
  report (excluded days are reported, never silently dropped).
- Roll rule: front contract until 5 exchange sessions before expiry, then next
  contract; no position is held across a roll in this study (flat by design),
  so no roll-gap P&L adjustment is needed. Expiry-week sessions are captured
  but excluded from the primary sample (liquidity/settlement effects), counted
  separately.

## 2. First hypothesis (frozen now, judged only on captured data)

Mechanism: the evening session overlaps US trading; COMEX-driven moves in
bullion during 19:00-21:00 IST may continue into the late session rather than
fully mean-reverting, because the price-setting market is still open.

- Signal (per contract, per day): at 21:00 IST, compute return from 19:00
  close to 21:00 close on bid/ask mid. If |return| >= 0.30%, take the sign as
  direction; otherwise no trade that day (counted as a no-signal day).
- Entry: 21:01 bar, executable side (ask for long, bid for short), 1 lot.
- Exit: 23:15 IST executable side, same day. No overnight holding, no stop,
  no target in the primary rule (adding either later is a new hypothesis).
- One trade per contract per day maximum; gold and silver are separate
  sub-samples, reported separately and pooled only descriptively.
- Costs: dated schedule from round 1 (CTT 0.01% sell, MCX 0.0021% both sides,
  SEBI Rs 10/crore both sides, stamp 0.002% buy, GST 18% on brokerage+MCX+
  SEBI, brokerage pinned to the actual tariff before judgement), plus slippage
  stress of 0/1/2 ticks per side on top of the captured spread.
- Primary metric: after-cost expectancy per trade in % of notional and in Rs
  per lot, with denominators (signal days / no-signal days / excluded days /
  closed trades). Win rate is reported with avg win/loss and profit factor;
  win rate alone is not edge.

## 3. Judgement bar (unchanged segment bar)

Judgement only at n >= 100 closed trades per contract (at most 1/day/contract,
so roughly 5+ months of capture if signals are frequent; longer if not — the
calendar does not lower the bar). Pass requires ALL of: after-cost expectancy
> 0 at 1-tick stress; day-block bootstrap 95% CI lower bound > 0; PF > 1.2;
ex-best-3 trades still positive; max drawdown and longest losing streak
reported; no single month contributing >50% of net. Anything less = UNPROVEN,
recorded as a dead end for this rule; improvements are new pre-registered
hypotheses judged on later data, never re-tuned on the judging sample.

## 4. Anti-overfit / integrity

- Threshold 0.30%, window 19:00-21:00 and exit 23:15 are frozen above before
  data exists. No parameter scan on captured data; any variant tried later is
  listed with its trial count.
- No future information: signal uses bars up to 21:00, entry is the next bar.
- Corporate-action/survivorship issues do not apply to bullion futures, but
  contract-spec changes and expiry exclusions are handled as in section 1.
- ML (scikit-learn etc.) is not used in this study; it would need labelled
  trades from this capture first and its own pre-registration.
- ChatGPT verifies capture manifests and arithmetic; Claude final review;
  Rakesh final approval before any alert/live step. Paper only until then.
