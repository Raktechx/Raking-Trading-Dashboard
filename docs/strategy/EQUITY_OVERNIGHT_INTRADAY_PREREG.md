# Equity short-term — overnight vs intraday decomposition pre-registration

Reviewer: Muse (Rakmuse), 28 Dec 2026. Research only, paper only, no signal,
no alert, no order. **Segment verdict: UNPROVEN, prospective priced n=0.**
Pre-registered BEFORE any decomposition result is computed or looked at.
Mechanism-family queue item (overnight vs intraday decomposition on adjusted
data), not a parameter grid, not a rescue of the failed swing Strong audit
or the negative 2020 fixed-rule replay. Those dead ends stay dead.

## Question and mechanism
How is daily close-to-close return split between overnight leg
(prev close -> open) and intraday leg (open -> close) for liquid Indian
equities, and is either leg large/stable enough to clear real costs?
Overnight risk bearing may be compensated differently from intraday trading.
A leg positive gross but below dated round-trip cost is a dead end.

## Data admissibility (gate before any run)
- Only a #172 manifest Muse has verified (counts/dates/gaps/adjustment/
  survivorship), or existing archive with limits stated. Existing swing
  archive is NOT corporate-action adjusted (46 overnight gaps >20% across
  43 symbols; demerger ex-date gap is not a tradable loss). Adjusted bars
  preferred; if unadjusted, symmetric exclusion from
  CORP_ACTION_CORRECTION_PREREG.md (|open/prev close - 1| > 20% suspect;
  genuine gaps only with exchange-notice source), flagged counts per split
  incl. zeros, result labelled diagnostic not evidence.
- Survivorship limitation stated, never treated as complete universe.
- No exchange-website data in backtest/simulation without written
  scope-specific permission/licence (PR #191); cross-checks only.
- Earliest actual date as manifest proves; missing window = UNAVAILABLE,
  never shrink judging period after seeing data.

## Frozen definitions
- Universe: dated liquidity pass known at the time (median daily turnover
  prior 60 sessions >= Rs 5 crore, prior sessions only). Failures counted.
- Legs: overnight = open/prev_close - 1; intraday = close/open - 1;
  close-to-close = close/prev_close - 1; interaction term reported.
  No winsorising in primary (winsorised = descriptive sensitivity only).
- Aggregation: equal-weighted daily cross-sectional mean per leg (one obs
  per trading day, primary unit; same-day symbols correlated). Pooled
  symbol-session distribution descriptive only.
- Splits: train first 60% of admissible trading days, judging last 40%,
  chronological. Tradable claim judged ONLY on judging split + prospective.
  No definition change after results; change = new pre-registration.

## Costs (pinned before run, dated)
raking/costs.py has no delivery-equity function: pin from official dated
sources delivery STT both sides, exchange charges, SEBI fee, stamp duty,
GST, DP charges, stated example brokerage; intraday charges separately if
claimed. Slippage stress 0/5/10 bps per side. Gross mean below dated
round-trip cost at 5 bps/side = not tradable, whatever the t-statistic.

## Pass bar (all required)
1. Judging after-cost expectancy >0 at 5 bps/side, day-block bootstrap 95%
   CI lower >0 (month-block sensitivity).
2. PF >1.2 judging; ex-best-3-days positive.
3. Judging >=250 trading days for decomposition claim; derived tradable
   strategy still needs 50-100 closed OOS/prospective trades.
4. Drawdown, losing streak, concentration (best-3-days share), regime
   split descriptive.
5. Accuracy with denominators: win rate, avg win/loss, PF, expectancy %/day.
6. Prospective/shadow before any alert/live step, then Claude final review,
   Rakesh final approval. Modelled/proxy/paper never proven live.

## Failure handling
Failing leg = recorded dead end with numbers; next hypothesis fresh
pre-registration. Subgroups descriptive only, never promoted from this study.

## Waiting on
Verified stocks_daily manifest/adjustment on #172, dated delivery-cost
pinning, ChatGPT verification, Claude final review/merge. No result exists.
Posted 28 Dec 2026 as research PR; ChatGPT to verify, Claude final review.
