# Live Desk D staging evidence (#156)

The owner-approved reference is `LIVE_DESK_D_reference.dc.html`; this build uses the specified midnight-navy/gold colors and local font fallback. No sample values are embedded in the production/staging artifact.

- Static preview: `docs/next/live-desk.html` (separate route linked from the existing staging workbench).
- Streamlit preview: `pages/next.py`, same exact HTML from the validated stage/Phase 2 pair. The previous research workbench stays available below.
- Generate local artifacts from the current checkout: `python -m raking.next_release --output-dir docs/next`. This reads only existing data files. It never starts the scanner, publishes a site, changes rules or sends alerts.
- The local browser counter calculates age from the recorded scan and matching source, not from a later health poll. The market-closed card displays the last scan, and an outdated/unavailable status is explicit. No network polling is added.
- ACT NOW requires the dated OPEN option record, unblocked cohort, and explicit recorded Telegram delivery; no historical inferred success. Stale marks do not imply live P&L. Open options use recorded premium mark and the same dated option-cost model for the hypothetical exit; equities show their recorded daily mark and unavailable verified net costs.
- TODAY counts dated unblocked option entries and priced closures, with incomplete net coverage suppressed. Swing, blocked and unknown cohorts are separate; historical reports and weekly review use the existing validated ledger. Index CE/PE checks each have six segments, unobserved conditions are not false.
- Responsive evidence: `python -m tools.live_desk_browser_check --site-dir docs/next --artifacts-dir browser-artifacts/live-desk`. CI uploads 360/390/768/1280 PNGs for actual data and separately labelled synthetic UI-only active/stale fixtures; no fixture is published.
- The original Pages release workflow packages only the original dashboard three-file allowlist, therefore this branch provides review artifacts, not a production deployment. Owner design approval, independent Muse verification and Claude final approval are required before a separate SWITCH PR. Do not alter the production route or scan/strategy/cost/Telegram files.
