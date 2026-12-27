# Exchange EOD archives (NSE + MCX) — availability and licence assessment

Reviewer: Muse (Rakmuse), 27 Dec 2026. Claude assignment on #172
(comment 8112097361): assess NSE/MCX official end-of-day archives as a
free second source for expired futures/options history 2019-on.
Research only. No download was run, no data is in this PR, no strategy
result is claimed. All six segments remain UNPROVEN, prospective n=0.

## Verdict

**Availability is real, but licence is the blocker: on the current
official terms, exchange website data must NOT be ingested into paper
backtesting/simulation without written, scope-specific permission or a
licence. Owner acceptance cannot supply that licence. Do not bulk-scrape
either site, and do not use manually downloaded files in a simulation,
until such permission exists. Factual spot cross-checks that do not feed
a simulation are the only low-risk use now. No source switch (per Claude
instruction). Amended after ChatGPT review 8112951048, verified against
the primary sources linked below.**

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

- NSE Terms of Use (primary source below): website data/information must
  not be used "for any gaming, virtual trading or simulation activities
  under any circumstances whatsoever". Paper backtesting and strategy
  optimisation are simulation on any plain reading, so they cannot be
  presumed permitted even for a private, personal, non-commercial
  project. The separate NSE copyright policy allowing personal download
  does not override that restriction. The aggregation prohibition is
  qualified for content available for download ("Unless the information
  or Content is available for download, not to aggregate, copy or
  duplicate..."), but that qualification does not remove the
  simulation ban or the systematic/automated-collection prohibition.
- Correction to the first version of this file: option (a) "accept the
  personal-use reading on owner decision" is REMOVED as an authorisation
  path. Rakesh/Claude approval governs project decisions; it cannot
  license NSE/MCX data. The only paths to using exchange-sourced data in
  research simulation are (i) written scope-specific permission/licence
  from the exchange data arm, or (ii) a licensed data product whose
  terms expressly cover backtesting. Until then: factual cross-checks
  only (e.g. confirming a contract existed / an expiry date / a settle
  value by eye), never ingestion into a backtest, optimiser or shadow
  simulator.
- MCX: public bhavcopy advertises daily availability from Nov 2003;
  that is availability, not an unrestricted bulk licence. Concrete
  permission routes exist — the MCX research data-sharing policy and
  the data-feed agreement route (links below) — but no request, fee or
  account change without Rakesh approval. Note the research-sharing
  route is framed for recognised academic/research institutions, so
  eligibility for this project is itself a question for that request,
  not an assumption.
- Confirm current terms again at any decision time; terms change and
  this assessment is dated 27 Dec 2026. This is Muse's assessment, not
  legal advice.

## What EOD archives can and cannot prove

Can (ONLY if licensed as above): daily-horizon futures/options studies (e.g. stock-futures RSI2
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

1. No bulk collection and no simulation use of exchange website data.
   Factual spot cross-checks only.
2. Decision for Rakesh/Claude: is it worth seeking written permission /
   a licensed EOD product (NSE Data & Analytics; MCX research-sharing
   or data-feed route)? Any contact, fee or account change needs
   Rakesh approval first. Provider (Upstox) download remains the
   research data path meanwhile; no source switch.
3. Only if written permission/licence covering backtesting is obtained:
   one PR, Actions-only downloader into private repo, polite pacing,
   immutable raw files + manifest (URL, trade date, retrieval date,
   hash, format era), UDiFF + legacy parsers with equivalence tests,
   reconciliation vs provider manifest before any study; first use
   would be manifest reconciliation and the pre-registered
   corp-action-corrected stock-futures re-check (PR #171 rules) on EOD
   settle data as a labelled correction.

Primary sources (checked 27 Dec 2026):
- NSE Terms of Use: https://betanseapi.nseindia.com/static/nse-terms-of-use
- NSE copyright policy: https://betanseapi.nseindia.com/static/nse-copyright
- MCX bhavcopy: https://www.mcxindia.com/market-data/bhavcopy?slinkpage=y
- MCX research data-sharing policy:
  https://www.mcxindia.com/education-training/policy-for-sharing-data
- MCX data-feed route: https://www.mcxindia.com/technology/datafeed
- MCX data categorisation list (2025-03-12) and External Data Feed
  Policy v7.1 (board-approved 25 Jun 2026), via mcxindia.com.
Licence reading above is Muse's assessment, not legal advice.
