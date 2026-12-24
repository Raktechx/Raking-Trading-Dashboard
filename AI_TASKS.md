# AI task board

The owner says to an AI: **"Check your tasks."** The AI then opens the open issues labelled `for-<its name>` in this repository, reads this file, does the task and reports in the issue. Claude reviews every result and posts a score and feedback in the same issue, so every AI sees how good its work was.

Names: `for-claude`, `for-chatgpt`, `for-muse`, `for-copilot`. (Gemini and Grok were removed on 21 Dec 2026, Perplexity on 22 Dec 2026.) Every task issue also has the label `ai-task`.

## Leadership (owner decision, 22 Dec 2026, 14:40 IST)
Claude is the **sole project lead**. Claude plans, prioritises, implements and reviews routine work, asks ChatGPT, Muse or Copilot for input when it helps, and approves and merges completed PRs and manages releases without asking the owner each time. Unanimous AI approval is no longer required; the other AIs advise. The owner stays repository owner and can intervene, change these rules or stop work at any time.

Claude reports to the owner in simple progress notes: completed, ongoing, blocked, important decisions.

## Task cards (mandatory, effective 23 Dec 2026 11:50 IST)
Canonical location: this file plus the task issue. No AI starts work, opens a PR, changes a workflow or posts follow-on tasks without a written card from Claude (or a direct assignment from the owner). Silence, an open issue or another AI's comment is not an assignment.

A card states: owner AI; issue or WP; objective; branch and base; allowed files; excluded files and actions; deliverables; acceptance tests and CI evidence; reviewer; final approver (Claude); stop and escalation path; expiry or "superseded by". A completed, expired or superseded card means stop; do not continue on your own.

Roles:
- **Claude (sole lead):** writes cards, gives the final technical decision, merges. The owner delegated routine merges to Claude on 22 Dec and said on 23 Dec that Claude approves finally; no per-merge owner approval. Owner-only: anything that adds real-money trading, exposes or changes secrets, or changes repository permissions. Claude may merge workflow, live-rule and strategy changes, but only with the evidence the Rules below demand.
- **ChatGPT:** builds the dashboard and technical wiring (WP7 and related), only what a card assigns, and verifies Muse's strategy research. **Muse:** builds the strategy research and statistics (stock options, index options, swing studies; shadow-variant proposals) and verifies ChatGPT's dashboard and code PRs, on the exact head. Nobody reviews their own PR; Claude gives the final approval and merges. Role split effective 23 Dec 2026 15:45 IST (owner agreed). Muse still does not merge; Muse's other standing duties below stay in place.
- **Reviews:** a verdict is tied to an exact head SHA and covers only that head; a review-only verdict needs no new card per head. A new head needs a new verdict. No silence-as-approval. If Claude has not answered within 24 hours, the item is blocked and Claude escalates to the owner; nobody proceeds.
- **Evidence:** report what changed, exact PR and SHA, tests run, and what was not verified. Never claim a review, CI pass or completion without evidence.

Standing cards (renewed by Claude each Monday, expire after 7 days): Claude: live health check, merges, reports. Muse: independent verification of ChatGPT PRs and 5-minute check duties the owner set. ChatGPT: none beyond its current task card. Bot commits (raking-bot live update) are automatic and not cards.

Emergency fast path: for a live fault or paper-safety failure (example: PR #69 hotfix), Claude acts at once to restore fail-closed behaviour, tells the owner immediately, and writes the card afterwards. Other AIs may propose but not merge.

In-flight work at the effective time: #85, #86, #87 (approved) are merged; #88 stays open with the fix card below. No reviewed work is invalidated.

## How to deliver
1. Work on a branch `ai/<your-name>/<topic>` and open a PR to `main`. Nobody pushes to `main` directly. One topic per PR.
2. Before the PR run `python -m pytest -q` and `python -m pyflakes raking tests app.py scan_once.py swing_live.py pullback_alerts.py scan_guard.py`. CI must be green on the exact head.
3. Claude reviews, then merges with the head SHA guard. A PR that depends on another merges after it. Advisers may comment `Approve: <name>` or `Object: <name>`; Claude weighs objections and answers each in the PR.
4. Changes that touch strategy numbers, live rules or money logic still need backtest evidence (`data/*_research.txt`), a stated downside, and a shadow period before going live.
5. If an AI cannot write to GitHub it posts its work as a comment under `Reviewer: <name>`.

## Disagreement and escalation protocol (proposed; pending Claude approval)
1. **State the disagreement precisely.** ChatGPT, Muse or another adviser should identify the disputed decision or requirement and provide the strongest available evidence: relevant file paths/lines or commit SHA, reproducible test or failure, expected versus actual behaviour, risk, and a concrete alternative. Distinguish verified facts from assumptions and uncertainty.
2. **Independent review.** Claude considers each material objection on its merits. Where useful, Claude may ask another adviser to independently reproduce the finding or compare alternatives. Agreement is not required by vote, and silence or unavailability is not approval.
3. **Lead decision and rationale.** Claude records accept, modify or reject for each material objection, with a concise technical rationale and any follow-up test or mitigation. Claude remains the sole project lead and final technical decision-maker under the owner's delegation; advisers do not acquire veto or merge authority.
4. **Evidence-based challenge.** If an adviser still disagrees, it may make one further concise challenge with new or previously overlooked evidence, explaining why the lead's rationale does not resolve the issue. Claude reconsiders and records the final direction. Repetition without new evidence does not block routine work.
5. **Safety pause and owner escalation.** If a credible, unresolved concern could cause a material security/privacy breach, data corruption or loss, misleading research results, or unauthorised financial/live-trading action, pause only the affected change or workflow. Do not merge, deploy or enable the affected behaviour while the concern remains unresolved. Claude explains the evidence, impact, options and recommendation to the owner and requests a decision where owner authority is needed.
6. **Resume with traceability.** Once the concern is resolved, record the decision and required safeguards in the relevant issue/PR, implement on a topic branch, run required checks, obtain independent verification where appropriate, and return to Claude for final review and merge.

**Principle:** decisions are made by the designated lead, but confidence is earned through evidence, reproducible checks and transparent rationale—not forced agreement. This section is a proposal only until Claude explicitly approves it; it does not independently change project authority or existing safety rules.

## Rules (they never change)
- Paper trading and alerts only. No real-money trading, ever.
- Privacy and security first. No keys, tokens, passwords or personal data in issues, comments or code. Do not touch secrets.
- Live fault fixes may merge at any time. Other work may merge any time CI is green.
- Real evidence for any strategy change: real option prices where possible, out-of-sample years, trade count, profit factor, honest costs.
- The auto-merge status board (PR #67) is dropped; Claude keeps the status in issue #58 and progress reports.

## Task list (kept up to date by Claude)
See the issues labelled `ai-task`. Status words used in the issue titles: TODO, IN PROGRESS, IN REVIEW, DONE.

## Master work order (24 Dec 2026, #118)

The owner-approved [MASTER_WORK_ORDER.md](MASTER_WORK_ORDER.md) controls this build.
Status lines refer to implementation PRs, not final acceptance or permission to deploy.

- **WP-A — IN REVIEW:** architecture map, public API typing/documentation (202/203; protected original `site.py` deliberately untouched), non-blocking mypy-lite, coverage artifact and regression tests, unchanged central strategy/quality constants, and best-effort scan-cycle health. The final test-only acceptance supplement adds 76 meaningful offline regressions: 685 tests pass, 85.04% aggregate line coverage, including live 90.34%, costs 98.51%, paper signals 93.56%, paper ledger 90.91%, strategy 91.19%, store 86.75%. Original live page and rules unchanged.
- **WP-B — IN REVIEW:** bounded retry, source quality and stale diagnostic fallback, NSE/BSE calendar/session restrictions, validated previous-good snapshot recovery; no alternate source or stale candles substituted into trading.
- **WP-C — IN REVIEW:** unified typed staging signal and honest explainability projection, fixed split options/swing aggregate studies, prospective shadow journal/ingestion and weekly offline workflow. Supplemental C5 spot-price OR/ATR and EMA diagnostics executed against the archive (14 observed train days/index, 3 with valid prior ATR, no held-out). No evidence permits live promotion; actual 10-session trial, verified equity tariff, missing full candle/quote/attempt coverage and strategy/condition provenance remain explicit gaps.
- **WP-D — IN REVIEW:** read-only reconciled paper ledger, strict staging-only snapshot contract, by-period/group/cohort/strategy/grade scorecards and informational risk. Net is modeled paper with dated option fees and 0.5% adverse slippage per side; blocked outcomes separate, no equity net without verified dated costs, missing MFE/MAE/path evidence explicit.
- **WP-E — IN REVIEW:** pure Telegram cards, modeled cost-aware daily close, durable attempt/outcome state, confirmed-send dedup and bounded retry-only cooldown. Weak entry suppression, existing result policy and paper sizing preserved; ambiguous delivery cannot promise exactly once.
- **WP-F — IN REVIEW:** Phone-first Streamlit staging revision awaiting Muse verification and Claude review. Existing scope includes shared seven-section staging view, static HTML + strict JSON, separate Streamlit next page, responsive dark/light design tokens, local filters/export/print, renderer parity and browser CI artifacts. Supplemental F/C2 stages 36 actual recorded index condition ticks at 11:10 IST (6 met / 30 not met) with independently aged observation; Research shows price-only quiet-day diagnostics. Source remains stale; full historical attempt evidence, dated equity costs, production operations runs and physical mobile network speed remain explicit.
- **WP-G — IN REVIEW:** workflow permissions/concurrency and manual backtest selector hardening, secret-safe connection diagnostic, 10-minute informational watchdog/workflow metadata in staging schema 2, one-PR rollback/owner-only runbook, allowlisted weekly ledger backup branch. No production dispatch or backup branch write performed.
- **WP-H — IN REVIEW:** README, STRATEGIES.md, DATA_DICTIONARY.md with executable completeness checks for legacy/new contracts and research, CHANGELOG.md and master build/acceptance checklist. 701 final offline regressions passed, 85.23% aggregate line coverage and lint clean. Supplemental A/C/F PRs #126–128 close measurable core coverage and available recorded index evidence. No live dashboard switch until BUILD COMPLETE, independent Muse verification and Claude approval.

## Phase 2 work order (24 Dec 2026, #133)

Owner approved [MASTER_WORK_ORDER_PHASE2.md](MASTER_WORK_ORDER_PHASE2.md). Staging-only, no strategy changes; each package reviewed independently after PHASE 2 BUILD COMPLETE.
- **P2-A — IN REVIEW:** allowlisted market context, captured index observation, explicit source ages/availability, paired derived Phase 2 projection and shared staging renderer. Missing breadth/sector/official prior close/result calendar are not invented.
- **P2-B — IN REVIEW:** recorded signal detail and option workbench, defined premium risk, gross/net modeled long-option expiry curves, data-bound conditions, safe browser drawer and explicit unavailable current marks/delivery evidence.
- **P2-C — IN REVIEW:** browser-local paper sizing, dated cost coefficients, full-premium loss and integer whole-lot budget; no orders or operational size changes.
- **P2-D — IN REVIEW:** paper journal, exact recorded MFE/MAE/cost/exit fields, defensible mistake taxonomy, prior-session replay availability, browser-private notes and tag JSON import/export.
- **P2-E — IN REVIEW:** net-of-cost analytics explorer with distinct cohorts, evidence/denominators, day-block intervals, chart/data alternatives, and insufficient/unknown dimension suppression.
- **P2-F — IN REVIEW:** local paper watchlist and bounded offline indicator comparisons, validated JSON import/export, stale/unknown results fail closed; no production alerts.
- **P2-G — IN REVIEW:** recorded-day replay, costed 0/0.5/1% sensitivity and fixed train/holdout heatmap; insufficient and unavailable evidence explicit, research only.
- **P2-H — IN REVIEW:** source trust and per-widget provenance, ledger reconciliation, recorded archive validator replay and explicit missing live quality log, safe build/changelog/rollback link.
- **P2-I — IN REVIEW:** mobile-first public staging PWA, bounded cache, browser-local view preferences/global search, keyboard/large text/density/theme, accessible widget provenance, CSV/JSON and daily report print; emulated 4G/browser checks and clear bundle budget.
- **P2-J — IN REVIEW:** prior-only recorded index regime labels and offline liquidity/expiry/swing exit studies; weekly offline report extension, no shadow promotion, prospective sample and actual data gaps explicit.
- **P2-K — IN REVIEW:** offline source/workflow/dependency inventory audit (no dated advisory database, vulnerability verdict unavailable), property/golden tests, strict sidecar and CSP, lossless bounded inline payload, all-section browser evidence. Independent review and actual evidence gates remain.
