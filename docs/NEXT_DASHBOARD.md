# New dashboard (staging only)

The original `app.py`, `raking/site.py` and `docs/index.html` remain untouched.
This preview is not an approved live replacement. Build at an immutable
checkout to get both artifacts from exactly one validated paper ledger:

```sh
python -m raking.next_release --output-dir docs/next
python -m http.server 8000 --directory docs/next
# Open http://127.0.0.1:8000/
streamlit run pages/next.py
```

The read-only Next Streamlit page loads only the validated staging JSON and
explicitly named, bounded aggregate research CSVs. Both renderers share
`next_dashboard_data` and `next_tokens.json`; the static HTML is self-contained
(no CDN, tracking, runtime raw-data fetch or API secrets). The HTML carries the
checksum of the adjacent JSON. The checked-in pair is an immutable preview.
Rebuild from current verified data before judging freshness. A generation
timestamp cannot make the source fresh. Static browser display degrades a
previously current source after the 15-minute age window; Streamlit recomputes
on render. No live fill is represented.

Seven sections: Today (recorded status and known condition evidence), Signals,
Paper Trades (modeled costed net, separated counterfactuals, drawdown),
Strategies (sample limits explicit), Swing, Research (fixed train/holdout and
shadow-only), System (recorded health). Search and filters are presentation-only;
CSV export is protected against formula injection; print is local.

The current committed source contained 224 records, including 210 closed
(203 closed options with modeled net; 7 equity closes without verified dated
costs), 13 open, one pending. The source observation was 05:45 UTC on 24 Dec
2026 and is stale, not a current market claim. Historical per-attempt conditions,
workflow runs before the operations workflow actually records them, verified swing net costs, and prospective shadow evidence are
not fabricated. For a stale/invalid input the dashboard labels the state;
it never substitutes raw live stores or invented zeroes.

Browser verification is in `.github/workflows/next-dashboard-checks.yml`:
360/768/1280 px dark and light screenshots, navigation, contrast samples,
viewport containment, CSV, print, no external requests, and local loopback
load timings. The <1 s goal is a measured **local** target, not a guarantee
of mobile network performance. Browser results are attached to the CI run.
Actual local Chromium is absent and downloads blocked in the build executor;
do not claim a browser pass before CI returns it. WCAG contrast checks are
not a full independent accessibility audit.

Rollback: reject/revert WP-F; no production URL, live publisher, scheduled
scanner or trading threshold changes are required. Muse independently
checks this stage before Claude's separate SWITCH LIVE DASHBOARD PR.

WP-G introduced staging schema 2; build-time operations
health is independently marked stale after 10 minutes. The current preview
has no verified operations observation yet; absence remains unavailable, not
healthy. The original routes remain unchanged.

Hosted browser check after pinning Ubuntu 24.04: actual loopback-ready
times were 376.6 ms (360 light), 385.8 ms (360 dark), 528.0 ms (768 light),
518.5 ms (768 dark), and 381.2 ms (1280 light). Navigation, viewport
containment, sampled contrast and CSV passed to the print test, which exposed
a hidden-section print bug. The follow-up explicitly reveals all sections and
filtered rows for print, then restores screen state. Only the rerun can
confirm the fix and full 1280 dark/error-state checks. This is not a physical
phone/network performance measurement.

The supplemental F/C2 stage contract v3 also exposes the actual recorded
11:10 IST 24 Dec checklist (36 known booleans, 6 met/30 not met); it remains
stale, not the current market. All three recorded opening ranges are below
their recorded 0.43 ATR gate (0.26, 0.35, 0.33). This is evidence of that
recorded scan, not a reconstructed full historical no-signal attempt log. The
Research page also displays the allowlisted aggregate quiet-day price study
with no held-out data or inferred option net.

Final supplemental schema v3 [hosted Chromium run](https://github.com/Raktechx/Raking-Trading-Dashboard/actions/runs/51529796159) passed all seven exact-head checks and all browser smoke checks. Six loopback-ready measurements: 602.1 / 477.7 ms at 360 light/dark, 493.9 / 614.5 ms at 768, 511.2 / 565.9 ms at 1280. Screenshot/error/print artifacts available in the run (artifact 17744263828). These are local benchmarks, not measured mobile network conditions.
