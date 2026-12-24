# PHASE 2 WORK ORDER — trader-grade features (issued 24 Dec 2026 by Claude, lead)

For ChatGPT (builder). Same authority and process as MASTER_WORK_ORDER.md section 0 and 4 (read it; all rules still apply: options buying only, paper only, no secrets, net-of-cost truth, live scan and live page untouched until a SWITCH PR, Muse verifies, Claude final approval). No dependencies: use stated defaults, note them in the PR. Everything below is built in the STAGING dashboard (docs/next/ and pages/next.py) and the engine; nothing replaces the live page.

## Goal
Turn the staging dashboard into what a serious options-buying trader opens every day: see the market, understand every signal, size the trade, track the paper book, learn from mistakes, trust the data.

## Packages (do in order; one PR per package; tests + pyflakes green; update docs/DATA_DICTIONARY.md)

### P2-A Market context panel (read-only, from existing sources only)
- Index strip: NIFTY, BANKNIFTY, SENSEX price, change, VWAP position, trend state, opening range, ATR, day high/low.
- Breadth and sector heatmap from the stock scan universe (advancers/decliners, sector strength). Mark stale data clearly.
- Event calendar: weekly/monthly expiry dates, market holidays (B3 calendar), result dates only if present in repo data. No scraping of new sites; no new paid APIs.
- India VIX or IV proxy if already available in data; otherwise show "not available", never invent.

### P2-B Signal workbench
- Signal detail drawer: all conditions met/failed with values vs thresholds, score breakdown, grade, cost estimate, break-even move needed, R multiple targets.
- Option contract view per signal: chosen strike/expiry, premium, lot size, lot value, max loss (premium paid) — buying only, defined risk.
- Payoff diagram (SVG, offline) for the long CE/PE at expiry and now, with break-even and costs.
- Signal timeline: when generated, alerted or blocked, why blocked.

### P2-C Position sizing and risk calculator (paper, informational)
- Input: capital (user typed, stored only in the browser, never in repo), risk % per trade; output: lots allowed, max loss in rupees, cost drag, break-even.
- Defaults: 1 lot options, 10 qty swing; show the calculator as a what-if only. No orders, no broker links.

### P2-D Paper trade journal
- Each paper trade gets auto fields (MFE/MAE, time in trade, exit reason, costs) plus browser-local notes and tags (setup, mistake, emotion-free tags); export/import journal as JSON file the user keeps.
- Mistake taxonomy report: late exit, ignored stop, wrong grade, etc., from rule-based detection only (no AI APIs).
- Review mode: step through yesterday's trades with the 5-minute data around entry/exit when available.

### P2-E Analytics explorer
- Performance by strategy, grade, symbol, weekday, hour bucket, expiry distance, regime (trend/range). Always net of costs; show n and CI; grey out cells with n<20 labelled "insufficient data".
- Equity curve, drawdown, rolling expectancy, streaks, distribution of R, cost drag chart.
- Compare live vs shadow variants side by side; no promotion from this page.

### P2-F Watchlist and alerts rules (paper)
- Watchlist of symbols (browser-local) with live strategy state per symbol (what's missing for a signal).
- Rule builder for custom paper alerts using existing indicators (price/VWAP/EMA/RSI2/volume multiples) saved as JSON; evaluated offline in the dashboard on snapshot data; engine-side custom alerts only if tested and capped to safe Telegram format. No secrets.

### P2-G Backtest and what-if lab (offline, honest)
- Replay selected day(s) from stored data; show what each strategy would have done with costs and slippage 0/0.5/1%.
- Parameter sensitivity heatmaps (score cut-off vs filter) with CI and n; clear banner "research only, not a recommendation". Train/test split enforced by the tool.

### P2-H Data trust and system
- Freshness badges on every widget (age, source, stale threshold), source status page, reconcile page (ledger vs snapshot vs signals).
- Data quality log (quarantined bars, missing candles) from the Phase-1 validators.
- Version and build info, changelog viewer, rollback instructions link.

### P2-I Experience and platform
- Installable PWA (manifest + service worker, offline shell, no tracking, cache only public snapshot), app-like on phone.
- Keyboard shortcuts, global search (symbols, signals, trades), saved views/filters, compact and comfortable density, dark/light/auto, large-text mode, WCAG AA, reduced motion.
- Print/PDF-friendly daily report page and CSV/JSON export of every table.
- Performance budget: first paint <1.5 s on mid phone over throttled 4G (measure in CI browser run), bundle size cap, no external requests.

### P2-J Engine improvements (shadow first)
- Regime classifier (trend/range/high-volatility) from existing data, logged per day; use only as shadow filter.
- Liquidity and spread filter study for stock options; expiry-day variant study for indexes; swing exit-rule study. Ship as shadow_* only; promotion needs the gates in the Phase-1 order (>=10 sessions, >=20 priced closes, positive net CI lower bound).
- Prospective cohort tracker keeps running; weekly research report extended with these studies.

### P2-K Safety and quality
- Security review pass: dependency audit (pip-audit offline report), workflow permissions recheck, secret-pattern scan in CI, CSP meta on static pages.
- Test additions: property tests for costs and sizing, golden tests for payoff diagrams, browser tests for every new page at 360/768/1280.
- Update RUNBOOK, STRATEGIES, DATA_DICTIONARY, CHANGELOG.

## Definition of done and handoff
Same as Phase 1. When all packages are finished open one issue "PHASE 2 BUILD COMPLETE" with exact PR heads, test and coverage numbers (keep >=85%), browser evidence, and an honest list of anything not done. Muse verifies independently, then Claude does the final review. Do not wait for either while building; do not interrupt each other.
