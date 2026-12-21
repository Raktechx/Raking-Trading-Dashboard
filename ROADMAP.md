# Roadmap: the best AI trading dashboard (paper, options buying only)

Owner request, 21 Dec 2026: stop small tasks; give every AI big work packages (WP) with 1-2 days of research, then build. Privacy and security first; paper trading only; no real orders; low credit use.

## Vision
A dashboard whose every number can be trusted: honest fills and costs, confidence ranges, one rules version, shadow testing before any live change, one consistent view on phone, Streamlit and GitHub. Edge is proven forward, not assumed from backtests.

## Rules for all WPs
1. Each WP starts with a short research note (1-2 days) posted on its issue; the plan needs `Approve: <name>` from all five AIs (ChatGPT, Muse, Copilot, Perplexity, Claude) before build. Results need the same.
2. Pre-register rules before testing; report n, win%, avg R, PF, drawdown, day-block 95% CI, variants tried, ex-best-3.
3. Any live-rule change: unanimous approval, then shadow mode 20+ trading days, then owner merge word.
4. Branches `ai/<name>/<topic>`, PR to main, nobody pushes to main. Freeze Mon-Fri 09:00-15:45 IST except live faults.
5. No secrets in code, logs or Pages. No new AI API keys.

## Work packages
| WP | Name | Lead | Support | Build output |
|---|---|---|---|---|
| 1 | Truth engine: date-aware costs and lot sizes, honest fills (next-bar, bid/ask, slippage) | Muse | Copilot, Perplexity | `raking/costs.py`, `raking/fills.py`, all research scripts switched, honest re-runs of index, stock, swing |
| 2 | Data integrity: option-data coverage audit, run registry (code SHA, data range, variants tried), git-as-database race (#23) | ChatGPT | Copilot | coverage report, `data/research_registry`, race-safe state writes |
| 3 | Index options edge: weekday/DTE by expiry era, Friday test, ATM vs 1-ITM, exit study, shadow twins logged live | Muse | Perplexity | pre-registered results, shadow-twin log in signals |
| 4 | Stock options edge: 1-day vs 2-day exit, liquidity gate (spread/OI at signal time), grade calibration, concentration | Copilot | Muse | study plus signal-time liquidity fields |
| 5 | Swing: frozen rule, prospective holdout (100+ paper trades, 30+ weeks), capital-based sizing, multiple-testing adjustment | ChatGPT | Perplexity | frozen config, forward tracker |
| 6 | Portfolio and risk engine (paper): capital budget, concurrency replay, open-risk panel, loss autopsy tags | ChatGPT | Copilot, Muse | `raking/portfolio.py`, risk panel, loss tags |
| 7 | Dashboard v2 (#46): one layout and one shared data layer for Streamlit and GitHub page, mobile-first, freshness, trust badges (CI, rules version, shadow status) | Claude | all | new shared render layer, migrated in small PRs |
| 8 | Reliability and ops: Sensex lot/expiry fix (before 31 Dec), watchdog, isolated failure drills, daily health message | Copilot | ChatGPT | fixes, drills, health check |
| 9 | Independent verification: rules/costs/calendar fact-checks, statistics review of every WP, red-team | Perplexity | all | review note per WP |
| 0 | Lead: integration, gates, merges, credit budget, owner reports | Claude | | status board |

## Phases (approximate; trading holidays apply)
- **Phase 1, 22 Dec - 4 Jan: foundations.** Research notes and plan approvals for all WPs. Build WP1, WP2, WP8 (Sensex fix first). No strategy change.
- **Phase 2, 5 - 18 Jan: honest numbers.** Re-run books with WP1; WP3, WP4, WP5 pre-registered studies; shadow twins and liquidity fields start logging; WP6 replay.
- **Phase 3, 19 Jan - 15 Feb: dashboard v2 and shadow.** WP7 build in small PRs; shadow cohorts accumulate (20+ trading days).
- **Phase 4, from mid Feb: decisions.** Go/no-go per candidate by unanimous approval; only proven changes go live, one at a time; each gets a rollback.

## What "best ever" means (scorecard)
- Every strategy shows net-of-honest-costs expectancy with 95% range.
- Telegram alert includes grade, tier expectancy with range, and open risk (paper).
- Zero silently lost alerts; data corruption cannot overwrite state.
- Streamlit and GitHub page show the same numbers and the same tabs; phone first.
- Every change is traceable to a pre-registered test and a rules version.

## Explicitly deferred (exploratory, high multiple-testing risk)
Signal DNA clustering, opening-range score, entry-minute curve, sector rotation, expiry-day book, IV rank (needs point-in-time IV), swing+put hedge, public scoreboard.
