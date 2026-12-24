# Streamlit staging page (WP-F3)

Start Streamlit in the usual way, then open the page named **next**
(route `/next`). The original `app.py` and production dashboard logic
are unchanged. This page is explicitly marked STAGING, paper only;
it does not switch the live dashboard.

The page calls the same read-only model as the static staging site,
with fixed paths `docs/next/staging_snapshot.json` and
`docs/research/` allowlisted aggregates. It never falls back to raw live
files, fetches quotes, controls orders or sends alerts. Missing/stale
snapshot status and generation/source dates remain visible.

All seven sections show the shared metrics, notes, tables and available
curves. Missing values display as **Unavailable**, not zero. Table search
and categorical filters affect only the visible rows and the explicit
CSV download; section-level metrics remain the common unfiltered model.
Text starting with spreadsheet formula markers is prefixed in both
displayed table cells and CSV to protect the application's native table
downloads as well as our explicit export. Actual numeric data retains
its value. Incomplete curves are withheld rather than interpolated.

Select Dark or Light at the top; both use the local shared design tokens.
The staging page uses responsive columns, native accessible tabs and
table overflow handling. Browser print prints the selected section;
CSV is the exact filtered-table export. There is no external CDN asset.

Validation: AppTest exercises the separate entry point and model-value
parity, theme switching, search, missing/stale states and CSV formula
safety. This is not a claim of actual phone viewport testing of the
Streamlit app or hosting/rollout verification. Static and Streamlit live
switching remain a separate reviewed release.
