# LIVE DESK — owner-approved final design (25 Dec 2026)

Owner chose design **D "Live market desk"** in the **original midnight-navy and gold colours**. Visual reference (markup, exact colours, sizes): `docs/design/LIVE_DESK_D_reference.dc.html`. Its numbers are SAMPLE values; the real build uses live data. Phone-first (390 px wide), must also work on desktop.

## Rules (unchanged)
Options buying only, paper trading only, alerts only, no real orders, no secrets, net-of-cost numbers, Telegram format untouched. Do not edit the live scan, strategies, costs or alerts. The ORIGINAL dashboard stays live and untouched until the owner approves a staging preview.

## Colours (exact)
bg #0A101C · panel #111A2B · border #223049 · text #E6EBF4 · muted #9AA7BC · gold accent #F0C674 · signal card bg #1A1608 / muted #CDB98A · profit #3DDC97 · loss #FF7A8C · nav #0D1424 · live banner bg #0F2A22 border #1E6B4F chip #12382C text #A7E8CC · stop/loss track #5A2430, profit track #14412F · inactive segment #223049. Fonts: Inter (text), IBM Plex Mono (numbers). Self-host or system fallback; no tracking.

## Live screen, top to bottom (priority order for a trader in a live market)
1. **Status banner**: MARKET OPEN / CLOSED, last update time with "N s ago" (live counter), health chips for Nifty, Bank Nifty, Sensex, Stocks from data/health or live_state. Stale data (> 3 min in market hours) turns the banner RED with the text "Data may be old". Closed market: grey banner, "Market closed, last scan HH:MM".
2. **ACT NOW**: one card per signal sent today that is still active (newest first): index/stock, strike, CE/PE, grade badge, entry / stop / target, lots, time, "alert sent to Telegram", "paper trade, no real order". Empty state: "No signal right now. A signal needs every check to pass."
3. **OPEN PAPER TRADES**: per trade profit/loss in points and rupees after costs, a stop-to-target bar with the current price marker, time in trade, exit rule.
4. **TODAY**: net after costs, trades, wins/losses.
5. **CLOSE TO A SIGNAL**: for each index, checks met of 6 as segments plus the missing checks in words (from live_state checks).
6. Bottom nav: Live · Trades · Review · More. **Review** holds Journal (calendar, weekly review, discipline), Reports, Filters, Playbook, restyled in the same colours. Swing and stock options appear as sections or tabs under Live and Trades.

## Build and delivery
- Build for BOTH the static GitHub Pages page and Streamlit with one shared data layer and identical numbers (parity test). Reuse existing journal/reports data; no new data sources.
- Stage first at docs/next/ and a Streamlit "next" page. Show screenshots (360/768/1280) for owner approval. Only after owner says OK does Claude merge a separate SWITCH PR with one-step rollback (tools/rollback script exists).
- Honest empty/stale/error states everywhere; never show sample numbers in production.
- Tests, pyflakes, coverage >= 85% stay green; no secrets; no external requests.
- Muse verifies, Claude approves. Nobody reviews their own PR.
