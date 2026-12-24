# MASTER WORK ORDER — Raking the Trader (issued 24 Dec 2026 by Claude, project lead)

Owner-approved. Applies to ChatGPT (builder). Muse verifies after ChatGPT finishes. Claude gives final approval and merges.
This order replaces all earlier cards. It is self-contained: ChatGPT needs nothing from Claude or Muse to start or finish. Do not wait; if something is ambiguous, use the default stated here and note it in the PR.

## 0. Non-negotiable rules (never break, even with full rights)
1. Options BUYING only. No selling/writing. Paper trading and alerts only. No real orders, no broker order APIs. BTC and crude oil stay removed.
2. Privacy and security first. Never print, commit, log or request passwords, tokens, API keys. Secrets live only in GitHub Secrets (owner adds them). No AI API keys in the repo. Keep owner email private.
3. The LIVE original dashboard (docs/index.html built by raking/site.py, app.py) and the live scan (scan.yml, scan_once.py, swing_live.py, pullback_alerts.py, scan_guard.py) must not break. Rebuild new things in new files and a STAGING location (docs/next/ and a Streamlit page named next). Switching the live page over happens only by a separate PR titled "SWITCH LIVE DASHBOARD", after Muse verifies and Claude approves. Never edit the live page builder in place before that.
4. Do not weaken CI, tests, pyflakes, costs, or the Telegram rules (simple format, no app name; weak stock-option signals not sent; swing sends only Strong RSI2 < 2).
5. Judge everything by NET profit after honest costs (raking/costs.py). No curve-fitting: train 16 Nov–10 Dec, test 11 Dec onward, min 20 closed trades per cell, day-block 95% CI, slippage 0/0.5/1%.
6. Sizing: swing shares = 10 qty, options = 1 lot. No cap on paper signals.
7. Bot commits use raking-bot. Never force-push main. One PR per work package, branch ai/chatgpt/<topic>, tests added for every change, pytest + pyflakes green.
8. Full rights inside this scope: ChatGPT may create/modify files, workflows (no secrets exposure, least permissions), tests, docs. Out of scope: real money, secrets, deleting history, changing repo settings.

## 1. Vision
A professional trading research cockpit: fast, clear, honest. Top-level engineering (clean modules, typed, tested, observable), top-level design (consistent system, readable on a phone first), top-level logic (every signal explainable, measured and costed).

## 2. Work packages (do in this order; each is one or more PRs)

### WP-A Foundation and quality
- A1 Module map and README architecture section (data flow: fetch → indicators → strategies → signals → paper ledger → snapshot → dashboard).
- A2 Type hints and docstrings on raking/*.py public functions; add mypy-lite check (non-blocking first).
- A3 Test coverage report in CI; add tests for gaps (target ≥85% on raking/ core, costs, signals, paper ledger).
- A4 Central config (raking/config.py or existing): all thresholds in one place, no magic numbers in strategies.
- A5 Structured logging + a health file (data/health.json: last scan time, per-source status, error counts) written each cycle.

### WP-B Data reliability
- B1 Retry/backoff and per-source fallback with clear "stale" flags; never crash the scan on one source.
- B2 Data validators (missing candles, zero volume, outliers) with unit tests; quarantine bad bars.
- B3 Holiday/half-day calendar handling for NSE/BSE; scan idles correctly.
- B4 Snapshot integrity: schema version, checksum, atomic write, previous-good fallback.

### WP-C Strategy engine (stock options, index options, swing)
- C1 Unified Signal object: id, strategy, symbol, side(CE/PE buy), entry, stop, targets, score 0–100, grade A/B/C, reasons[], costs estimate, timestamp, lot size.
- C2 Explainability: every signal lists the exact conditions met/failed (already partly in checks); store in the snapshot.
- C3 Parameter study harness (offline): grid over score cut-offs 60–80, grades, filters; reports gross and NET R, profit factor, win rate, drawdown, CI, per cell n≥20. Output docs/research/*.md and CSV. Never auto-apply results to live; propose via PR with evidence.
- C4 Stock-options: study why grade B negative and A positive; test regime filter (index trend/VIX bucket), time-of-day filter, liquidity filter (OI/volume/spread). Ship only changes with positive net CI lower bound or clearly flagged "shadow".
- C5 Index options (NIFTY/BANKNIFTY/SENSEX): zero-signal study (why quiet days), opening-range and VWAP/EMA variants, expiry-day handling, ATM strike selection and premium sanity limits.
- C6 Swing: universe widening (already decided), RSI2 Strong only to Telegram; add trend and liquidity filters; hold-rule and exit study.
- C7 Shadow mode: new variants run as shadow_variant/shadow_* fields, logged and measured, never alerted, for ≥10 trading days before promotion.
- C8 Walk-forward report generator run weekly by workflow, committed as docs/research/weekly.md.

### WP-D Paper-trading ledger and risk
- D1 Ledger with entry/exit, honest costs, slippage model, MFE/MAE, time in trade; reconcile test: ledger totals == snapshot totals.
- D2 Net P&L field in snapshot (public-field allowlist update, contract version bump, tests).
- D3 Daily/weekly/monthly scorecards: net P&L, expectancy, PF, win rate, max drawdown, streaks, by strategy and by grade.
- D4 Paper risk guard (informational): daily loss/ trade count display, no cap on signals.

### WP-E Alerts
- E1 Telegram formatter module with golden tests (simple format, no app name).
- E2 Dedup, cooldown per symbol/strategy, tiered alert fields; failure-safe (alert failure never stops scan).
- E3 Daily summary message at close (net result, signals count, blocked reasons) — simple text.

### WP-F New dashboard (STAGING only, docs/next/ + Streamlit "next")
Design system: one tokens file (colors, spacing, type scale), dark and light, mobile-first (360px), accessible contrast (WCAG AA), no external CDNs that leak data, no tracking.
Pages/tabs: 
1. Today — market status, data freshness badge, live signals, why-no-signal explainer per index (conditions met/failed).
2. Signals — table with grade/score/reasons, filters, blocked signals with reason.
3. Paper Trades — open/closed, net P&L after costs, equity curve, drawdown.
4. Strategies — per-strategy scorecards, grade A/B/C performance, CI and sample size shown honestly (“insufficient data” when n<20).
5. Swing — candidates, Strong list, RSI2.
6. Research — weekly walk-forward, parameter studies, shadow variants vs live.
7. System — health.json, last scan, source status, workflow runs, version.
Rules: reads ONLY snapshot/allowlisted data; empty states and error states designed; page loads <1 s on mobile; single self-contained HTML + JSON; print/export CSV.
Parity: static and Streamlit must show identical numbers (parity test).
Visual check: render with headless browser in CI (screenshots at 360/768/1280 px) saved as artifacts.

### WP-G Reliability and operations
- G1 Workflow audit: least privilege, concurrency groups, timeouts, no secret echo.
- G2 Scan watchdog: if no update >10 min in market hours, write health flag visible on dashboard.
- G3 Runbook docs/RUNBOOK.md: outage steps, rollback (how to restore the original page), how to rotate secrets (owner action).
- G4 Backup of data/ ledger weekly to a release asset or branch (no secrets).

### WP-H Documentation
README, STRATEGIES.md (each strategy: logic, parameters, evidence, costs), DATA_DICTIONARY.md (every snapshot field), CHANGELOG.md.

## 3. Definition of done (every PR)
Tests added and green, pyflakes clean, no secrets, live page untouched until SWITCH PR, docs updated, PR description lists: what changed, evidence/numbers (net of costs), risks, rollback. Update AI_TASKS.md status line for the package.

## 4. Process
- ChatGPT works through WP-A→H without waiting. Do not ask owner or Claude for permission inside scope; make the stated default and note it.
- When ALL packages are done, ChatGPT opens one issue "BUILD COMPLETE" with a checklist linking every PR.
- Muse then re-checks everything: reruns tests, recomputes research numbers independently, reviews each PR for the rules in section 0, tests staging dashboard on phone widths, tries to break it. Muse posts "Verified: <item>" or "Defect: <item>".
- ChatGPT fixes defects. Claude then does final review and approval, then the SWITCH LIVE DASHBOARD PR is merged (Claude merges). Nobody reviews their own PR.
- Emergency only: if the live scan fails, anyone may open a minimal fix PR labelled EMERGENCY.

## 5. Acceptance (final)
Live scan stable 5 trading days; staging dashboard parity test green; net P&L shown honestly; every signal explainable; no secrets anywhere; owner can roll back in one PR (RUNBOOK).
