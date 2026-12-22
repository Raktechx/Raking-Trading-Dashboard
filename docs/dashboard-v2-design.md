# Dashboard v2 — paper trading design

## Layout
- Header: paper-only badge, snapshot as-of time, rules version and freshness; stale or missing is never green.
- Overview: today's signals, open paper positions, modelled net P&L with explicit cost-model provenance; verified net P&L only when date-aware costs and fill provenance are available, health and last scan.
- Index options / Stock options / Swing: same compact cards, entry, target, stop, exit, delivery and result; separate eligible signals from confirmed Telegram delivery. Keep swing and option cohorts separate.
- Filters: blocked, weak, failed and unconfirmed are distinct; shadow outcomes are not executed trades.
- Health: per-feed last scan, freshness, last alert, errors, and a redacted alert preview. Explain unknown and stale states.
- Reports: monthly and segment summaries with counts, R-based win rate and profit factor, total R, drawdown from initial zero, and net P&L only when cost and fill provenance support the claim. Label legacy modelled option P&L as unverified estimates; do not equate complete numeric coverage with verified costs. Display per-group valid-R denominators, missing data and sample size. Show paper vs actual provenance.
- Phone: single-column cards, responsive metric grid, accessible text labels alongside color, keyboard navigation, no wide mandatory tables.

## Delivery
1. Report integrity fixes and regression fixtures (this PR).
2. Agree shared versioned snapshot contract and public/private field allowlist with Claude; never publish secrets, raw responses or private journal notes.
3. Build shared read-only aggregation and parity tests for Streamlit and static output, including stale/missing data, mixed versions and failed delivery.
4. Migrate overview and tabs, then journal, monthly reports and health. Retire duplicate tables only after checking consumers; list removals in PR.
5. Verify phone layout and accessibility, pytest and pyflakes, exact-head review by Claude and statistical review by Muse.

No trading, order, sizing, strategy or deployment changes. Live changes require separate approval and shadow evidence. This design is a proposal, not an assertion of completed migration.
