# Index options: which extra filters help? (1 Jan 2027)

Offline replay (idx_sim.py, modelled ATM option prices, costs+slippage), base = live rules with max stop 3.0 ATR.
Train 2022-24 / test 2025-26. 14 filters tried in one pass, so treat any single winner with care (multiple-testing risk).

| Filter | Train n / net / PF | Test n / net / PF |
|---|---|---|
| Base (live) | 122 / +10.7k / 1.05 | 123 / +71.0k / 1.41 |
| Entry by 09:45 only | 91 / +25.7k / 1.18 | 105 / +78.2k / 1.54 |
| Previous 2-day move in trade direction > 0 | 90 / +28.3k / 1.20 | 95 / +93.5k / 1.74 |
| VIX >= 13 | 91 / +17.3k / 1.12 | 79 / +61.9k / 1.51 |
| VIX <= 20 | 101 / +37.8k / 1.29 | 120 / +64.9k / 1.39 |
| Gap in trade direction >= 0 | 87 / +26.0k / 1.18 | 79 / +12.5k / 1.11 |
| Calls only | 43 / +18.7k / 1.34 | 42 / +76.3k / 2.47 |
| Puts only | 79 / -8.0k / 0.94 | 81 / -5.3k / 0.96 |
| Nifty / Bank Nifty / Sensex | PF 1.96 / 0.63 / 1.22 | PF 1.22 / 1.99 / 0.94 |

Reading: filters that help in BOTH periods are "previous 2-day move with the trade", "entry by 09:45", "VIX >= 13" and "calls only".
All of them cut the number of signals by 15-65%; none adds signals. The model may undervalue puts (live paper: 4 puts +7.6R), so
no side is dropped. No live change yet: to avoid fitting to noise, log the previous 2-day move on every signal and re-test
after 20 more priced closes. Per-index splits flip between periods, so they are noise.
