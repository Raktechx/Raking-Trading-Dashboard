# Stock-futures swing research results (issue #165 follow-up)

Research only, paper only. **Verdict: shadow only — no cell passed the
pre-registered pass bar (test-period bootstrap lower bound > 0 under
conservative costs); edge not proven. Do not promote, do not add alerts.
No live, scanner, dashboard, execution or Telegram change.**

## Method and limits

- Pre-registered in issue #165 comment 8095282801 before results,
  following Claude's decision memo 8095214114 (stock-futures swing lead,
  holds 3/5/10, ATR stop ≤ 2×, 5× cost filter, pass bar unchanged).
- Universe: current top-50 F&O whitelist from `raking/config.py`
  (current-list/survivorship proxy — no point-in-time F&O membership in
  repo). Data: cached daily bars 2021-01-01–2026-12-18.
- **Underlying-proxy model, not traded futures fills.** No contract-wise
  stock-futures bars exist yet (#167 logger collects them
  prospectively, subject to its private-storage gate). Basis, actual
  roll, dated stock lots and SPAN/ELM margin are unverifiable here;
  roll allowance is modelled, rupees are not claimed — % of notional
  and R are the headline units (₹5,00,000 notional sensitivity for the
  flat brokerage component).
- Signal T close, entry T+1 open (note: differs from the equity swing
  2%-below-close limit entry — that variant was not pre-registered
  here and was not tested). Long = swing leader pullback (turnover20
  ≥ ₹10cr, price ≥ ₹50, ATR% ≤ 8, close > SMA200, 126-day momentum
  top 30%, RSI2 < 2); short = exact mirror (RSI2 > 98). 2×ATR14 stop
  (gap-through at open, stop-first same day), 2×ATR target, time exit
  at hold close. Non-overlapping per symbol/direction/hold/filter.
- Costs: `raking.costs.fut_charges_detail` (dated STT on sell leg) +
  slippage 0.05%/side conservative headline + roll allowance across
  month-end expiry. Train 2022–2024 / test 2025–2026, month-block
  bootstrap 95% on total net %.

## Market context (measured, not asserted)

- Median sampled ATR% of the universe: **2.49% of price** per day —
  roughly 3× the ~0.8% index daily move in Claude's memo, confirming
  stock futures are the right place to look on move-vs-cost grounds.
- Conservative round-trip cost at ₹5L notional after the Apr-2026 STT
  rise: **0.175%** of notional (0.115% at base slippage). A 2×ATR
  target is ~5% of price, about **28× round-trip cost**.
- **The 5× cost filter therefore never binds** in any cell (it would
  only reject signals with ATR% below ~0.44%, which this universe
  essentially never prints at RSI2 extremes). Filter on/off rows are
  identical — reported as-is rather than tuning the multiple after
  seeing results. If Claude wants a binding filter, it needs a new
  pre-registration (e.g. based on expected hold move, not target).

## Test-period (2025–2026) results, conservative costs

| Dir | Hold | n | Win% | PF | Avg R | Total R | Total % | Ex-best-3 % | Boot 95% % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| long | 3 | 72 | 56.9 | 1.56 | +0.059 | +4.2 | +34.9 | +13.5 | [-20.1, +87.9] |
| long | 5 | 68 | 52.9 | 1.13 | -0.008 | -0.5 | +11.0 | -13.1 | [-61.5, +78.7] |
| long | 10 | 67 | 56.7 | 0.95 | -0.050 | -3.3 | -6.9 | -33.7 | [-99.7, +81.4] |
| short | 3 | 73 | 58.9 | 1.44 | +0.112 | +8.2 | +29.5 | +15.3 | [-16.4, +80.9] |
| short | 5 | 71 | 59.2 | 1.40 | +0.113 | +8.1 | +35.9 | +17.6 | [-33.9, +103.8] |
| short | 10 | 69 | 63.8 | 1.48 | +0.169 | +11.6 | +55.2 | +28.5 | [-19.9, +134.3] |

Total % sums per-trade % of notional; it is not a portfolio return
(simultaneous positions and margin/capital are not modelled).

## Reading the evidence honestly

- **No test cell has a bootstrap lower bound above zero.** Pass bar
  failed everywhere; nothing is promotable from this study.
- Long side decays with hold in test (3d PF 1.56 → 10d PF 0.95) after
  a strong train (10d PF 2.01, boot lower +35.5) — classic regime
  decay, not a stable edge. Long-3 is the least-bad long cell and the
  only long cell positive ex-best-3 in test.
- Short side looks better in test than train (train avgR ≈ 0 to
  negative at 3/5d) — the mirror image of the long decay, consistent
  with a weaker 2025–26 tape for leaders rather than a proven short
  edge. Selecting short-10 now would be picking the best test cell in
  hindsight.
- Full-period long-3 is the only cell with a positive full-period
  bootstrap lower bound (+15.4), but the pre-registered bar is the
  test period, and it fails there.

## Verdict and next step

**Shadow only.** If Claude wants prospective evidence, the honest
candidates to shadow (pre-registered, not promoted) are long-3 and
short-10 via the #167 logger once its private-storage gate is
resolved — 20 priced shadow closes with positive conservative lower
bound before any alert, per the brief. Otherwise drop. Index futures
stay dropped per Claude's memo; commodities not started.
