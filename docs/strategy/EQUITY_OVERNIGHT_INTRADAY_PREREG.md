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
  43 symbols; demerger ex-date gap is not a tradable loss). A stored-shard
  audit (396,132 private daily rows, 1,240 plans) proves rows exist, not a
  complete point-in-time universe or a uniform adjusted basis; a single
  symbol control suggesting retrospective scaling is not blanket adjustment
  permission. Primary evidence requires adjusted bars with stated lineage.
  If unadjusted, the run is diagnostic only: the >20% suspect flag
  (|open/prev close - 1| > 20%, CORP_ACTION_CORRECTION_PREREG.md) uses the
  observed open, so for the overnight leg it is a post-entry diagnostic,
  never a causal entry filter or proof of tradability; no
  outcome-conditioned removal from any tradable primary sample. Flagged
  opportunities stay in the denominator, flagged counts per split incl.
  zeros, with/without-flagged both reported, neither a tradable claim.
- Price basis pinned before any run: price-return vs total-return stated;
  a price-return overnight leg excludes dividend entitlement and must say
  so. Adjusted ratios alone cannot set nominal costs: costs use nominal
  as-traded prices/units (equal-weight basket primary; 10-share scenario
  descriptive only), with historical identity/lineage per symbol.
- Survivorship limitation stated, never treated as complete universe.
- No exchange-website data in backtest/simulation without written
  scope-specific permission/licence (PR #191); cross-checks only.
- Earliest actual date as manifest proves; missing window = UNAVAILABLE,
  never shrink judging period after seeing data.

## Frozen definitions
- Universe: same eligible population for both legs, frozen on data
  finalised through the session BEFORE the entry-close session (T-2
  relative to the decomposition date T; median daily turnover over the
  60 sessions ending T-2 >= Rs 5 crore). The overnight leg buys at the
  T-1 close auction, so finalised T-1 turnover/eligibility is not
  assumed known before that auction's order cutoff, and no completed
  session's price/turnover may justify a fill at that same close.
  Point-in-time security identity, actual consecutive exchange
  sessions. Failures counted.
- Paired ledger: one eligible symbol-day row per symbol per session with
  prev_close/open/close and missingness flags. Missing open/close/
  prev_close and corporate-action-contaminated opportunities stay in the
  original denominator; daily coverage reported; an absent prior session
  is never silently bridged (prev_close is the previous exchange session;
  a symbol absent then is ineligible that day and counted).
- Legs on the same paired panel: overnight = open/prev_close - 1;
  intraday = close/open - 1; close-to-close = close/prev_close - 1, with
  r_CC = r_ON + r_ID + r_ON*r_ID computed per symbol-day, then averaged
  daily; interaction never inferred from product of independent means.
  No winsorising in primary (winsorised = descriptive sensitivity only).
- Aggregation: equal-weighted daily cross-sectional mean per leg (one obs
  per trading day, primary unit; same-day symbols correlated). This is a
  research basket, not the existing 10-share swing portfolio: nominal
  basket notional Rs 10,00,000 rebalanced daily, equal weight per eligible
  name, whole shares rounded down, residual cash earns 0 and is reported;
  varying basket size N reported per day. Missing prices are unknown,
  never investable zero/cash: a known no-fill may hold cash, an unknown
  fill/return stays unknown, daily coverage is reported, and a
  pre-registered missingness sensitivity (unknown leg return bounded at
  the day's observed 5th/95th percentile) accompanies any daily basket
  figure; a basket return from observed names only is descriptive unless
  full eligible capital is accounted for. Pooled symbol-session
  distribution descriptive only.
- Splits: train first 60% of admissible trading days, judging last 40%,
  chronological; calendar endpoints fixed from the admissible day count
  and recorded before any return is computed. Tradable claim judged ONLY
  on judging split + prospective. No definition change after results;
  change = new pre-registration.
- Execution proxy: open/close bars are not guaranteed auction fills.
  Overnight leg = buy T-1 close auction, sell T open auction, delivery
  (BTST) product assumption stated explicitly, delivery charges both
  sides; intraday leg = buy T open auction, sell T close auction,
  same-day cash/intraday product. Known no-fill counted in denominator
  and held as cash; unknown fill stays unknown (above), never assumed
  filled at bar price beyond the stated slippage stress. Long-only;
  no short-order action.

## Costs (pinned before run, dated)
raking/costs.py has no delivery-equity function: pin from official dated
sources delivery STT both sides, exchange charges, SEBI fee, stamp duty,
GST, DP charges, stated example brokerage. Each economically implementable
long-only leg costed separately: overnight leg at delivery charges,
intraday leg at same-day cash/intraday charges. Slippage stress 0/5/10 bps
per side. Gross mean below dated round-trip cost at 5 bps/side = not
tradable, whatever the t-statistic.

## Pass bar (all required)
Either leg may pass, so the two legs are judged jointly with Bonferroni
adjustment (per-leg alpha 0.025); never select by highest observed win rate.
1. Judging after-cost expectancy >0 at 5 bps/side, day-block bootstrap
   (block length 10 trading days, 10,000 replicates, seed 20261228)
   one-sided 97.5% lower bound (2.5th percentile, Bonferroni per-leg
   alpha 0.025) >0; month-block sensitivity reported.
2. PF >1.2 judging, PF computed on daily net basket returns
   (sum of positive days / |sum of negative days|); ex-best-3 judging
   days positive.
3. Judging >=250 trading days for decomposition claim; derived tradable
   strategy still needs 50-100 closed OOS/prospective trades (prospective
   counts are plumbing floors, not proof of power).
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
Posted 28 Dec 2026 as research PR; amended same day per ChatGPT reviews
8148193098 (paired population/causal timing, price basis/execution,
decision statistic) and 8148416344 (T-2 universe freeze, unknown-not-cash
missingness, nominal basket notional/rounding, BTST assumption, one-sided
bound label) before any return computation. Claude final review.
