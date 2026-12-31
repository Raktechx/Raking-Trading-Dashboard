# Index options: do looser filters give more signals without losing money? (31 Dec 2026)

Owner asked for more signals. Offline test (idx_sim.py, 5-min bars 2022-26, modelled ATM option prices, 4R, costs and slippage).
Variants were fixed before running; train = 2022-24, test = 2025-26. Modelled prices, so a guide only, not proof.

| Variant | Train n / net / PF | Test n / net / PF |
|---|---|---|
| Current (range >= 0.43 ATR, 15-min trend, to 10:00, window 3) | 113 / -16.6k / 0.90 | 99 / +54.4k / 1.41 |
| Range >= 0.35 | 186 / -42.9k / 0.84 | 153 / +7.9k / 1.03 |
| Range >= 0.25 | 309 / -91.8k / 0.79 | 221 / -19.1k / 0.94 |
| No range filter | 387 / -111.9k / 0.79 | 256 / -32.4k / 0.92 |
| No 15-min trend | 144 / -50.9k / 0.77 | 147 / +30.1k / 1.14 |
| Entries to 10:30 | 146 / -31.1k / 0.85 | 112 / +50.9k / 1.34 |
| Breakout window 5 | 121 / -24.7k / 0.86 | 104 / +45.4k / 1.32 |
| Range 0.35 + window 5 | 199 / -53.9k / 0.82 | 162 / -8.4k / 0.97 |

Result: every looser variant is worse than the current rules in both periods. More signals came with lower profit.
Decision: no live parameter change. Current rules stay (RULES_VERSION unchanged). Script: the loop in this file's table, using idx_sim.signals/run.
