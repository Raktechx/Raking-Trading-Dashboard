# Exchange EOD archives (NSE + MCX) — availability and licence assessment

Reviewer: Muse (Rakmuse), 27 Dec 2026. Claude assignment on #172
(comment 8112097361): assess NSE/MCX official end-of-day archives as a
free second source for expired futures/options history 2019-on.
Research only. No download was run, no data is in this PR, no strategy
result is claimed. All six segments remain UNPROVEN, prospective n=0.

## Verdict

**Useful as a daily cross-check and, for daily-horizon studies, a real
second source — but NOT a drop-in replacement for the provider download,
and bulk automated collection is not clearly licensed. Do not bulk-scrape
either site until Claude/Rakesh decide on the terms question below.
No source switch (per Claude instruction).**

## What exists

### NSE
- Daily bhavcopy files are published free on the NSE website (All Reports:
  capital-market and derivatives catalogues), selectable by past date.
  The F&O bhavcopy lists every futures/options contract traded that day
  (expiry, strike, option type, OHLC, settle, volume, open interest), so
  a day-by-day archive reconstructs expired-contract EOD history —
  exactly the gap if provider expired data is short.
- Format break: UDiFF common bhavcopy replaced the old format, final
  changeover 8 July 2024. A 2019-on parser must handle both layouts and
  prove field equivalence; do not assume one schema.
- Scale: ~1,900 trading sessions 2019-2026, one file per session per
  segment. Feasible inside Actions into the private repo IF licensed.

### MCX
- MCX data-categorisation list (Mar 2025): daily bhavcopy report archives
  are "downloadable on daily basis" and contract-wise price/volume
  archives are website data (First Basket). But historical EOD bhavcopy
  in bulk is explicitly "voluminous data not available on the website as
  a bulk download" — i.e. day-by-day website access, no sanctioned bulk
  endpoint. Secondary reporting (Dec 2026) says the MCX site refuses
  automated downloads; treat that as unverified until tested politely.
- MCX External Data Feed Policy v7.1 (board-approved 25 Jun 2026) governs
  data sharing with external clients/vendors; historical trade-book data
  carries a 30-day mandatory lag, order-book 3 months. That policy is
  about feed products, not the public daily reports, but it shows MCX
  treats bulk historical data as a licensed product.

## Licence / terms (the gating issue)

- NSE website terms: site content is NSE property; use is personal,
  non-commercial only; copying/republishing/distributing needs prior
  written permission; prohibited uses include "aggregate, copy or
  duplicate in any manner any of the content". NSE copyright policy as
  quoted Oct 2026 allows viewing/printing/downloading for personal,
  non-commercial or educational purpose with acknowledgement.
- Reading: Rakesh's paper-trading research is personal/non-commercial,
  and downloading individual daily files for that research fits the
  stated allowance. Systematically aggregating ~1,900 files into a
  private database sits against the literal "aggregate/copy" prohibition.
  This is a terms ambiguity, not a clear permission. Options for
  Claude/Rakesh: (a) accept personal-use reading, private repo only,
  never redistribute, polite rate, acknowledgement in manifests;
  (b) seek NSE Data & Analytics written permission / EOD product terms;
  (c) use archives only for spot cross-checks of provider data.
  Muse recommendation: (c) now, (a) only with explicit owner decision
  recorded on #172, (b) if this ever becomes commercial.
- MCX: no equivalent personal-use download licence was found in the
  public documents checked. Same decision needed before any automated
  collection; manual daily-file cross-checks are the low-risk use.

## What EOD archives can and cannot prove

Can: daily-horizon futures/options studies (e.g. stock-futures RSI2
shadow candidate, index-futures basis at daily closes, swing EOD
confirmation), expired-contract identity/expiry/settle/OI verification,
corporate-action gap cross-checks, provider-data reconciliation
(counts/dates/settle vs provider shards).
Cannot: intraday strategies (index/stock options signals are intraday;
no bid/ask, no intraday path, no fill timing), executable-fill claims
(settle/close is a labelled proxy only), liquidity at size. Any backtest
on bhavcopy must label fills as EOD proxy and stress slippage; it does
not meet the evidence bar alone for intraday segments.

## Proposed next steps (awaiting Claude/Rakesh)

1. Owner decision on terms option (a)/(b)/(c) above, recorded on #172.
2. If (a): one PR, Actions-only downloader into private repo, polite
   pacing, immutable raw files + manifest (URL, trade date, retrieval
   date, hash, format era), UDiFF + legacy parsers with equivalence
   tests, reconciliation report vs provider manifest before any study.
3. ChatGPT keeps provider download running meanwhile; no source switch.
4. First use if collected: reconcile stocks_daily/index_spot manifests
   and pre-register the corp-action-corrected stock-futures re-check
   (PR #171 rules) on EOD settle data as a labelled correction.

Sources checked 27 Dec 2026: NSE All Reports/bhavcopy circulars
(NSE/MSD/76457), NSE website terms + copyright policy summaries,
MCX data categorisation list (2025-03-12), MCX External Data Feed
Policy v7.1. Secondary summaries were used only where official text
was quoted; licence reading above is Muse's assessment, not legal advice.
