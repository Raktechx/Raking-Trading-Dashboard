# Commodities (MCX) round 1 — cost model + data availability (no strategy)

Reviewer: Muse (Rakmuse), 26 Dec 2026. Claude assignment #172: commodities
round 1 = cost model + data availability, no strategy yet. Research only,
paper only. **Verdict: segment UNPROVEN; no backtest is possible from our
current data source, so no accuracy/profit claim can be made. Prospective
capture while contracts are live is the only honest path with Upstox.**

## Data availability (checked 26 Dec 2026)

- This repo has no MCX code, instrument keys, bars, cost entries or logger
  (code search `MCX`: 0 results).
- Upstox live contracts: instrument keys are `MCX_FO|<token>`; Historical
  Candle V3 works for the current/front contract while it is live
  (community reports: CRUDEOIL and GOLD FUT 1-/5-minute candles incl. OI).
- **Expired MCX contracts are NOT available via Upstox**: expired-instruments
  APIs cover NSE/BSE only; MCX expiry discovery returns `UDAPI100011`, and
  even a known expired key returns no candles (Upstox staff replies, Nov–Dec
  2026, community threads 18916 / 16215 / 19488). There is no historical
  instrument master for expired MCX keys.
- Consequence: any multi-expiry historical backtest built on Upstox alone
  would be impossible or survivorship-biased (only the live contract's own
  life is visible). Options, in order: (a) prospective capture of live
  contracts now (bid/ask, OI, roll dates) under the private-storage gate,
  so a clean dataset accrues; (b) a licensed historical MCX dataset
  (contract-wise, as-traded) — spending decision for Rakesh/Claude, not
  assumed; (c) continuous/stitched series only as a labelled proxy with
  roll-gap handling pre-registered, never as executable P&L.
- Session: non-agri MCX trades Mon–Fri 09:00–23:30 IST (23:55 when the US is
  off DST, approx Nov–Mar). Evening = US overlap, usually the liquid/
  volatile window; overnight gaps vs COMEX/NYMEX are a first-order risk.
  Any future hypothesis must pre-register session, roll rule, expiry
  blackout and gap treatment before results.

## Cost model (non-agri futures, rates checked Dec 2026)

Per round trip, notional N (buy and sell legs each ~N):

| Component | Rate | Side |
|---|---|---|
| CTT | 0.01% | sell |
| MCX transaction charge | 0.0021% | both |
| SEBI turnover fee | Rs 10/crore = 0.0001% | both |
| Stamp duty | 0.002% | buy |
| Brokerage (example tariff) | lower of Rs 20 or 0.03% | per order |
| GST | 18% of (brokerage + MCX + SEBI) | — |

Ex-brokerage total = 0.0172% of notional. Worked examples (brokerage at the
example tariff; broker tariff is an assumption to pin before any study):

| Notional | Ex-brokerage | With brokerage | % of notional |
|---|---|---|---|
| Rs 60,000 (mini-lot scale) | Rs 10.32 | Rs 52.80 | 0.0880% |
| Rs 1,00,000 | Rs 17.19 | Rs 64.39 | 0.0644% |
| Rs 5,00,000 | Rs 85.96 | Rs 133.16 | 0.0266% |
| Rs 10,00,000 | Rs 171.92 | Rs 219.12 | 0.0219% |

Mini lots are brokerage-heavy: fixed per-order fees, not CTT, set the hurdle
at small notional. Slippage is additional and must be measured from captured
bid/ask (tick values differ per contract: e.g. crude mini 1 tick = Rs 10);
no slippage number is assumed here. Agri contracts differ (CTT exempt,
lower SEBI fee) and are out of scope for round 1. Rates change with Finance
Acts/MCX circulars — date-pin the schedule in any pre-registration.

## What round 2 needs (no strategy until then)

1. Claude/Rakesh decision: prospective capture design + private storage
   (same gate as the futures logger), contract shortlist with live lot/tick
   specs verified on MCX, capture fields (bid/ask, depth if available, OI,
   roll/expiry calendar).
2. Only after capture is running (or a licensed dataset is approved):
   pre-register the first hypothesis (session, rule, exits, costs dated,
   slippage stress, judgement n) before looking at results.
3. Evidence bar unchanged: after-cost expectancy > 0, bootstrap 95% lower
   bound > 0, PF > 1.2, normally n >= 50–100 prospective/OOS, ex-best
   positive. Until then commodities = UNPROVEN, no signal, no alert.
