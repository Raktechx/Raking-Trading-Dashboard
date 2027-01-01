# Index options: other time frames and entry windows (1 Jan 2027)

Owner: any timeframe, any strategy, profit is what counts. Offline test, same method as INDEX_LOOSEN_TEST_31DEC.md
(5-min bars 2022-26, 15-min made by combining them, modelled ATM option price, costs + slippage, wide-range + 15-min-trend filters).
Train 2022-24 / test 2025-26. Net in rupees per 1 lot, all three indices.

| Setup | Train n / net / PF | Test n / net / PF |
|---|---|---|
| 5-min, range to 09:30, entries to 10:00, 4R (current) | 113 / -16.6k / 0.90 | 99 / +54.4k / 1.41 |
| same, 3R | 113 / +13.0k / 1.09 | 99 / +19.9k / 1.15 |
| same, entries to 11:00, 4R | 156 / -27.2k / 0.88 | 121 / +44.1k / 1.27 |
| 5-min, range to 10:15, entries to 11:30 (any R) | 208 / -46k to -80k / 0.68-0.83 | 155 / -106k to -132k / 0.47-0.59 |
| 15-min bars, range to 10:15, entries to 11:30 | 392 / -55k to -89k / 0.83-0.90 | 295 / -179k to -208k / 0.58-0.63 |
| 15-min bars, entries to 13:00 | 509 / -107k to -145k / 0.79-0.85 | 374 / -214k to -245k / 0.60-0.64 |

Result: later entries and slower candles lose clearly in both periods (more trades, worse net). Only the early
9:35-10:00 breakout shows an edge, and even that is unstable in 2022-24. Option buying loses to time decay and costs once
the move is slow. No change made. Next candidates: swing-signal ATM calls (see STRATEGY.md), stock swing hold tests.
