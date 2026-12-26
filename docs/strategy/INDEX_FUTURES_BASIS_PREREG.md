# Index futures — expiry basis-discount pre-registration (research only)

Registered 26 Dec 2026, before any result, before the index-futures
segment download/manifest exists. Paper/alerts only, no real orders.
Segment status: **UNPROVEN**. Prior index-futures proxy grid (#166,
RSI2 / 20-day breakout / EMA filter, long+short, 2/3/5/10-day holds on
spot-proxy bars) found no candidate and is a dead end — it is not
re-tuned here. Claude dropped index futures as a trading target on
that evidence; this is a fresh, mechanism-based family under the
owner's all-segments order (#172), judged by the same full bar.

## Rejected family, with arithmetic (not tested, not selectable)

Daily overnight capture (buy close, sell next open) pays a full
futures round trip every day. Corrected arithmetic (ChatGPT review
8099094117, verified independently): at equal entry/exit Rs 10 lakh
notional, `fut_charges_detail` with default Rs 80 round-trip brokerage
gives Rs 284.948 (0.0284948%) pre-Oct 2024 and Rs 659.948 (0.0659948%)
Apr 2026+ before ticks. 0.10-0.15% is therefore NOT a demonstrated
universal round trip; it is only a specified adverse assumption
(e.g. Apr 2026+ charges 0.066% plus ~0.017-0.042% slippage per side
at that size; smaller notionals are brokerage-heavier). The family
is recorded as an untested hurdle, not "no plausible premium": it
needs a gross overnight mean above the dated charges plus measured
slippage, every day. Low turnover remains a requirement.

## Hypothesis (one primary rule, frozen)

Mechanism: index futures are cash-settled against the spot index at
expiry, so a futures discount to spot five sessions before expiry
must converge to zero by settlement unless the spot itself falls.
Buying a discount larger than the full round-trip cost is buying
convergence, not forecasting direction — but the position still
carries outright index direction risk for five sessions, which is
exactly what the test must price.

Frozen rule, per index (NIFTY, BANKNIFTY, SENSEX), per monthly expiry:

- Signal session: the close 5 trading sessions before expiry day
  (expiry day itself excluded from the count; exchange holiday
  calendar as recorded in the manifest).
- Discount = (spot close − front-month futures close) / spot close
  on the signal session, both from the downloaded contract/spot
  data. No spot-proxy P&L: entry and exit are futures/settlement
  prices only.
- Trade only if discount > 0.15% (fixed now, above the round-trip
  cost range; never re-tuned on judging data).
- Entry: next session open of the same contract, 1 lot, long only.
  No stop, no target, no early exit — the convergence claim is
  specifically about settlement.
- Exit: expiry settlement price as recorded in the manifest. If the
  manifest has no settlement price, or spot/futures closes cannot be
  date-aligned, the run stops and reports the gap; no substitute
  exit is invented after seeing data.
- One position per index at a time by construction (monthly expiry).
  Indices are reported separately and pooled; pooled n counts
  expiry-events, and the three indices in the same month are not
  treated as independent in the bootstrap (month-block resampling).

## Data and costs

- Source: private backtest data (#176) once the index-futures
  segment manifest is posted on #172 — expired contract OHLC plus
  spot, with expiry dates, lot sizes and settlement fields verified
  from the manifest before any number is computed. Earliest honest
  date per manifest; no fabricated history.
- FEASIBILITY GAP (frozen now, ChatGPT 8099094117 verified): current
  #176 alone CANNOT run this test. Merged downloader persists only
  timestamp/OHLC/volume/OI (`ROW_FIELDS`/`FIELDS`), not exchange
  final settlement prices; expired-contract discovery is limited to
  about six months, so 3 indices x ~6 monthly expiries yields at
  most ~18 expired events before filtering — below the n>=50 bar;
  contract tick size is labelled `provider_raw_unverified` and must
  not be inferred from raw provider units; no point-in-time exchange
  calendar is established. Before any run, an independently verified
  official source for settlement prices, expiry dates/calendar, tick
  and lot history must be frozen in an amendment; no market-data
  substitution (close-as-settlement), no new paid data or permission
  change without owner/Claude decision. If those sources cannot be
  established within authorised private research, record the study
  UNAVAILABLE/UNPROVEN — that is a valid outcome, not a failure to
  work around.
- Costs: dated futures charges from `raking/costs.py` as merged at
  run time (function names and rates reported in the result), plus
  slippage stress of 0, 1 and 2 ticks per side (tick from the
  verified official source above, never raw provider units).
  Primary judgement at 1 tick per side. `fut_charges_detail` uses
  one flat exchange rate and one date: before any run, verify dated
  venue-specific (NSE vs BSE) charges and the official cash-
  settlement/exercise/broker treatment of an automatic expiry —
  settlement is not assumed to be an ordinary execution with sell-
  side charges. If that treatment cannot be verified, stop and
  report; do not compute a result on assumed charges.
- Lot sizes are dated (e.g. NIFTY 65, BANKNIFTY 30, SENSEX 20 in
  Dec 2026; earlier periods differ) — taken from the manifest per
  contract, never assumed constant. Results reported per lot in
  rupees and as % of entry notional.

## Baseline (convergence vs beta, frozen now)

Settlement basis converges by definition even if spot falls; an
outright long future does not lock in convergence profit. Frozen
baseline: unconditional same-contract long on ALL eligible expiry
events (same signal session, next-open entry, hold to settlement,
same costs/stress), regardless of discount. Primary inference is
the incremental outcome of the discount-filtered rule versus this
baseline on paired expiry events (month-block paired bootstrap,
support counts and uncertainty reported), alongside the outright
after-cost expectancy. Report directional upside/downside split
and stress for both. No threshold selection from holdout. If
n<50, inputs unavailable, or the incremental/baseline hurdle
fails, the segment stays UNPROVEN.

## Judgement (full bar, no exceptions)

- Split frozen now: train 2019–2022, test 2023–2026 (by expiry
  date; if data starts later, train is whatever precedes 2023 and
  the shortfall is stated, not backfilled). The rule has no fitted
  parameters, so train is reported for regime honesty; judgement is
  on test plus prospective shadow.
- Denominator first: all expiries examined, signals fired, trades
  taken, per index and pooled, with win rate and its denominator,
  average win/loss, profit factor, after-cost expectancy in % of
  notional and rupees per lot.
- Pass requires all of: after-cost expectancy > 0 on test;
  month-block bootstrap 95% CI lower bound > 0; PF > 1.2;
  ex-best-3 trades still positive; drawdown, longest losing streak
  and per-index/per-year concentration reported; robustness across
  the 0/1/2-tick stress. n is expected to be small (at most ~12
  expiries per index per year, fewer after the discount filter) —
  if test n < 50, the segment stays UNPROVEN however good the
  numbers look, and prospective shadow logging is the only next
  step. Modelled/proxy/paper is never called proven live.
- Descriptive only, never selectable: discount distribution across
  all expiries, and outcomes at 0.10%/0.20% thresholds. If the
  primary rule fails, it is recorded as a dead end; a different
  threshold or entry offset needs a fresh pre-registration judged
  on data not used here.
- Promotion, if the bar is ever met, still needs Claude final
  review and Rakesh final approval, with risk controls, before any
  alert/live step.

## Next step

Wait for the #176 index-futures manifest on #172, verify its fields
against the requirements above, then run exactly this rule once and
post the full result (pass or fail) on #165/#172 for ChatGPT
verification and Claude final review.
