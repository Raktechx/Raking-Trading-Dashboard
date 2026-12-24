# SWITCH LIVE DASHBOARD — presentation and routing release

Owner requested 24 Dec 2026 on #118. Phase 1 #131 and Phase 2 #146
are independently verified integrations; this separate release keeps their
strategy, costs, filters, trade sizing, Telegram policy and data contracts
unchanged. It is **not** approval to promote shadow variants or place orders.

## Route and freshness

- GitHub Pages root `docs/index.html` becomes a CSP-pinned, relative redirect to
  `docs/next/`; historical overview/index/stock/swing/trade/journal/report/
  filter/playbook bookmarks map to their closest new panels. The original
  renderer remains intact, writing `docs/legacy.html`, and can be opened from
  the new dashboard. PWA scope stays under `/next/`, never the root.
  The bot-owned root HTML is deliberately **not** edited in this PR, avoiding
  a conflict with advancing scan commits. The first normal post-merge
  original renderer writes the redirect and current legacy page together.
- The scanner's **only** workflow change is a bounded, best-effort presentation
  refresh after successful existing snapshot publication (normal, exit-update,
  close). No schedules, providers, trading commands, alerts, state, privileges
  or retry policy change. An unmatched source or failed pair build does not
  replace a validated pair with fabricated values. The root dashboard updates
  on idle Today and has explicit refresh elsewhere.
- Streamlit `app.py` now uses the already verified shared renderer. It checks
  every minute for the two public checksum-linked files at one immutable
  repository revision, rejects redirects/oversized/invalid/mismatched data,
  and uses only a validated bundled pair as an explicitly stale fallback.
  The original entrypoint is retained as `app_legacy.py`. No new secret,
  external dependency, raw order data retrieval or market API is introduced.
  Research archive tables are read from the app's checkout, separately from
  the remote pair; new weekly archive tables require a host checkout refresh.
- Missing health/operations telemetry remains unavailable. Actual recorded
  market-feed age and source observation are not upgraded by generation time.

## Claude release checklist (not executed by builder)

1. Muse independently verifies this exact PR head, source hashes, CI including
   root deep links and browser widths, safe fallback, rollback rehearsal, and
   the scope diff; Claude approves exact head. Confirm current market data
   and compare the pair to the current validated source immediately before
   switching. A captured timestamp that has aged is not fresh.
2. Verify existing Pages source and Streamlit app.py hosting revision. No
   hosting settings are changed. The intended automatic route is the
   existing branch-based `main/docs` Pages source; the manual Actions
   artifact workflow may be used **only** if that is already the approved
   source. If Actions-only hosting is configured, do not silently switch
   settings or promise automatic publication; obtain a separately verified
   routing decision first.
3. A long-running scan shell started before the merge will not acquire the new
   presentation command until its next clean run. Claude verifies the runner
   revision and a normal healthy scan/close after switching. Avoid a
   duplicate scan or restart while alerts are active. Confirm the exact
   released page, current pair, actual source timestamp, feeds and health;
   public UI must not show unavailable/mismatched data as current.
4. Keep five actual trading sessions of stability evidence. Prospective
   shadow gates are separate, untouched, and not a release prerequisite.

## One rollback PR

Claude records the actual full main SHA immediately before merge and the
actual switch merge SHA; never guess them. From clean current main, create a
rollback topic (e.g. `git switch -c ai/chatgpt/rollback-live-dashboard`). Run:

```sh
bash tools/rollback_live_dashboard.sh PRE_SWITCH_MAIN_SHA SWITCH_MERGE_SHA
```

Use the real 40-character hashes: for the released #147 switch,
`d88d97b63c6170bcef31e65142daeabb7cb4a4c2` (its actual first parent)
and `dea4eae5ccdf57740b75ef4d26c0c5156a273a9c` (merge).
The script validates the exact parent/ancestry and refuses later routing
edits, except the known lead-reviewed Pages-only #150 workflow revision
`e838f9e5523be691395b299c9f61e63554238efa`. It checks that workflow against
this exact revision and fails closed on any further routing changes.
It also hash-checks the test-only browser workflow that uses one historical
matched capture, and restores the pre-switch browser workflow on rollback.
It restores the exact prior app, site builder and renderer, removes only
switch additions, and copies the **current** original HTML from
`docs/legacy.html` to root. The actual Pages source is Actions, so rollback
preserves the approved #150 schedule, permissions, concurrency and
current-main race guard, switching its artifact command to the read-only
`raking.legacy_pages_release`. The latter packages current original
`docs/index.html`, validated `docs/snapshot.json` and `docs/trades.csv`
only, never a historical paired replacement or raw records. It intentionally
preserves moving records, snapshots, archives and the latest generated
staging artifacts; no old data is restored. One reviewed rollback PR,
not a reset or force-push. The original scanner will regenerate its original
root on the next cycle. The latest original HTML must be present and
verified; do not deploy a historical stale root instead.
After Claude's rollback merge, verify both original hosted routes and next
scan timestamps. Do not change hosting settings, dispatch production, or
touch strategy to roll back this presentation release.

Reviewer: ChatGPT
