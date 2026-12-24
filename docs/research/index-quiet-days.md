# Index quiet-day price diagnostics (WP-C5 supplemental)

Source: committed spot index OHLC archive, 2022-01-03 09:15 – 2026-12-04 15:25 IST (bar starts). SHA-256: `07fee2dd09933d8f32e7db226fd9f45f62f125a8da3dd6d7f514885660cce54c`.
The frozen train window is 2026-11-16 through 2026-12-10; held-out begins 2026-12-11. No observed session is synthesized. No held-out data if the archive ends before the boundary.

## Method and coverage

- Spot index 5-minute OHLC only (not the actual futures/OI/volume scanner inputs). Require exact valid opening bars, unique timestamps, positive finite OHLC. Full standard-day coverage means 75 bars 09:15–15:25. Prior daily ATR(14) uses 14 true ranges from the previous 15 **complete observed standard sessions**, never the evaluation day. If any of the prior 15 observed sessions is incomplete, ATR is unavailable. Missing entirely unobserved sessions cannot be detected from this archive alone; these are not independently verified exchange daily candles.
- OR15: 09:15–09:30 opening range, evaluate closed candles 09:35–10:00. OR30 shadow: 09:15–09:45 range, closed candles 09:50–10:30. Price break means a close beyond OR high/low with last inside within 3 candles. EMA alignment uses spot EMA20/50 on known previous/current closed bars (50-bar warmup); no future bars. The width ratio is opening range width / prior ATR, compared at full precision (only floating-point equality tolerance of 1e-12), not rounded to match a displayed label. Below threshold is a **quiet-opening-range proxy**, not an observed no-signal session.
- Compare fixed 0.35, 0.43 (existing configured threshold), 0.50. No selection or tuning. Each cell counts index-days with known evidence, not independent trades. An unknown ratio remains unavailable; an absent day is not a zero.
- Morning completeness is separate from full-day coverage; the ratio itself uses only the opening bars, and price-break diagnostics require only the specified morning window. Missing or conflicting data never establishes no signal. EMA is a spot proxy, not volume-weighted VWAP or the higher-timeframe futures filter.

| Split | Index | Window | Threshold | Observed days | OR/ATR known | Below width | Morning known | Price break days | EMA known | EMA-aligned break days | Joint known | Width passes | Width + price break | Width + EMA break |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| train | NIFTY | OR15 | 0.35 | 14 | 3 | 1 | 14 | 12 | 14 | 8 | 3 | 2 | 1 | 1 |
| train | NIFTY | OR15 | 0.43 | 14 | 3 | 2 | 14 | 12 | 14 | 8 | 3 | 1 | 1 | 1 |
| train | NIFTY | OR15 | 0.5 | 14 | 3 | 3 | 14 | 12 | 14 | 8 | 3 | 0 | 0 | 0 |
| train | NIFTY | OR30 | 0.35 | 14 | 3 | 0 | 14 | 11 | 14 | 8 | 3 | 3 | 3 | 2 |
| train | NIFTY | OR30 | 0.43 | 14 | 3 | 2 | 14 | 11 | 14 | 8 | 3 | 1 | 1 | 1 |
| train | NIFTY | OR30 | 0.5 | 14 | 3 | 3 | 14 | 11 | 14 | 8 | 3 | 0 | 0 | 0 |
| train | BANKNIFTY | OR15 | 0.35 | 14 | 3 | 0 | 14 | 10 | 14 | 8 | 3 | 3 | 2 | 1 |
| train | BANKNIFTY | OR15 | 0.43 | 14 | 3 | 2 | 14 | 10 | 14 | 8 | 3 | 1 | 0 | 0 |
| train | BANKNIFTY | OR15 | 0.5 | 14 | 3 | 3 | 14 | 10 | 14 | 8 | 3 | 0 | 0 | 0 |
| train | BANKNIFTY | OR30 | 0.35 | 14 | 3 | 0 | 14 | 9 | 14 | 8 | 3 | 3 | 3 | 2 |
| train | BANKNIFTY | OR30 | 0.43 | 14 | 3 | 1 | 14 | 9 | 14 | 8 | 3 | 2 | 2 | 1 |
| train | BANKNIFTY | OR30 | 0.5 | 14 | 3 | 3 | 14 | 9 | 14 | 8 | 3 | 0 | 0 | 0 |
| train | SENSEX | OR15 | 0.35 | 14 | 3 | 2 | 14 | 11 | 14 | 7 | 3 | 1 | 1 | 1 |
| train | SENSEX | OR15 | 0.43 | 14 | 3 | 2 | 14 | 11 | 14 | 7 | 3 | 1 | 1 | 1 |
| train | SENSEX | OR15 | 0.5 | 14 | 3 | 3 | 14 | 11 | 14 | 7 | 3 | 0 | 0 | 0 |
| train | SENSEX | OR30 | 0.35 | 14 | 3 | 1 | 14 | 10 | 14 | 8 | 3 | 2 | 2 | 1 |
| train | SENSEX | OR30 | 0.43 | 14 | 3 | 2 | 14 | 10 | 14 | 8 | 3 | 1 | 1 | 1 |
| train | SENSEX | OR30 | 0.5 | 14 | 3 | 3 | 14 | 10 | 14 | 8 | 3 | 0 | 0 | 0 |
| heldout | NIFTY | OR15 | 0.35 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | NIFTY | OR15 | 0.43 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | NIFTY | OR15 | 0.5 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | NIFTY | OR30 | 0.35 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | NIFTY | OR30 | 0.43 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | NIFTY | OR30 | 0.5 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | BANKNIFTY | OR15 | 0.35 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | BANKNIFTY | OR15 | 0.43 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | BANKNIFTY | OR15 | 0.5 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | BANKNIFTY | OR30 | 0.35 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | BANKNIFTY | OR30 | 0.43 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | BANKNIFTY | OR30 | 0.5 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | SENSEX | OR15 | 0.35 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | SENSEX | OR15 | 0.43 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | SENSEX | OR15 | 0.5 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | SENSEX | OR30 | 0.35 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | SENSEX | OR30 | 0.43 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |
| heldout | SENSEX | OR30 | 0.5 | 0 | 0 | unavailable | 0 | unavailable | 0 | unavailable | 0 | unavailable | unavailable | unavailable |

## Interpretation and decision

NIFTY: 14 observed, 3 valid ratio, 2 below 0.43, 12 price-break and 8 EMA-aligned break days; BANKNIFTY: 14 observed, 3 valid ratio, 2 below 0.43, 10 price-break and 8 EMA-aligned break days; SENSEX: 14 observed, 3 valid ratio, 2 below 0.43, 11 price-break and 7 EMA-aligned break days. The archive has no held-out observations; strict ATR coverage is limited by incomplete prior observed sessions.

These diagnostics cannot determine why the live scanner did or did not produce any signal. The archive lacks futures volume, genuine VWAP, option-chain OI and timestamped executable ATM/expiry premiums. The separate historical candidate-feature and modeled-premium archives are not actual attempts or verified fills. No strategy trades, net INR/R, PF, win rate, equity curve, CI or evidence of positive edge have been computed here. No valid held-out strategy test is established. The exact live threshold, EMA/VWAP, position and alert rules remain unchanged. Prospective complete-session, dated lot/cost and independent price/source evidence must be gathered separately before any reviewed promotion.

CSV: [index-quiet-days.csv](index-quiet-days.csv). Existing recorded options evidence: [master-options.md](master-options.md). Prospective preregistration: [shadow-protocol.md](shadow-protocol.md).
