# Equity swing (short-term) — accuracy pre-registration (Muse, 26 Dec 2026)

Research only, paper/alerts only. No code, signal, exit, sizing, alert or
dashboard change. Workflow (Rakesh, 26 Dec 2026 20:46 IST): Muse + ChatGPT
work first and reply all results on GitHub, then Claude final review, then
Rakesh final approval. Nothing here promotes the segment.

## Verdict first: UNPROVEN

The recorded swing record cannot support an accuracy or profitability claim.
The funnel, not the win rate, is the story.

## Recorded funnel on main `83ec6905` (`data/swing_events.csv`, 3–24 Dec 2026)

- 32 SIGNAL rows; 1 CANCELLED (daily-range sanity gate); 31 eligible orders.
- 12 BOUGHT, 16 NOT FILLED, 3 still pending at last event (24 Dec).
  Fill rate 12/28 resolved = 42.9% (Wilson 95% 26.5–60.9%); 12/31 eligible
  = 38.7% (Wilson 95% 23.7–56.2%). Denominators stated both ways on purpose.
- Entry is a next-session limit at 98% of signal close
  (`pullback_alerts.py`: RSI2 < 2, limit 0.98, SL 6 ATR, TP 2 ATR,
  hold 10 sessions, modelled COST 0.3% round trip). A fill therefore
  requires price to fall to the limit; every NOT FILLED row shows
  low > limit. Fills are adversely selected by construction — the trades
  taken are the ones that first moved against the signal. Any accuracy
  number that ignores the unfilled 57–61% overstates the system.
- 7 closed of 12 bought (5 open): 4 TARGET, 3 TIME, 0 SL. Wins 5/7 =
  71.4% but Wilson 95% is 35.9–91.8% — compatible with a coin flip.
- Planned reward:risk under current rules is 2 ATR : 6 ATR = 0.33.
  Ignoring time exits, target-before-stop must exceed 75% just to break
  even before costs. Median signal SL distance is 25.5% of price
  (range 7.7–39.7%), so "no stop hit yet" is weak evidence: the stop is
  very wide. Closed-trade R (pnl / entry-to-SL distance, gross):
  +0.333, +0.333, +0.543, +0.025, +0.333, −0.393, +0.333; sum +1.51R,
  mean +0.22R over n=7, with three of seven trades run under older 1.0
  reward:risk rules — mixed-rule cohort, not a clean sample.
- Recorded exit percentages already include the flat 0.3% modelled cost
  (`net()` in pullback_alerts.py), not dated delivery charges. ChatGPT's
  cost audit (verified by Muse, #52) shows real delivery charges are
  material at qty 10 and flip at least one recorded winner negative.
  Modelled ≠ proven.

## Pre-registered prospective cohort (frozen before new results)

1. Cohort: every swing SIGNAL from the first session after Claude accepts
   this note, under rules frozen at acceptance (record rule version +
   parameters in the cohort header). Rule changes start a new cohort;
   cohorts are never pooled for a pass/fail call.
2. Denominator discipline: report SIGNAL → eligible → filled → closed
   counts with every exclusion reason (cancelled, not filled, lapsed,
   busy-symbol suppression). Primary accuracy denominator is closed
   filled trades; fill rate is reported alongside, never hidden.
3. Fills: limit-fill rule as coded (fill at min(open, limit) when
   low ≤ limit) labelled as a bar-based proxy; gap-through-SL exits at
   open as coded; same-bar SL/TP ambiguity resolved SL-first (as coded)
   and counted. No retrospective re-pricing.
4. Costs: dated delivery charges per trade (brokerage, STT delivery
   both sides, exchange, SEBI, stamp, GST) via `raking/costs.py` once
   ChatGPT's verified swing cost model lands; until then report gross,
   flat-0.3% modelled, and standard-example net side by side, labelled.
   Slippage stress 0 / 0.1 / 0.5% per side.
5. Primary metric: after-cost expectancy in R (R = entry-to-SL distance)
   and % per closed trade; secondary: win rate with Wilson interval,
   avg win/loss, profit factor, target/SL/time exit mix, fill rate,
   holding days, max drawdown and longest losing streak on the
   chronological closed sequence, ex-best-3 expectancy.
6. Judgement: no accuracy verdict before n ≥ 100 closed filled trades
   in one frozen cohort (at ~12 fills per 3 weeks recorded, that is
   roughly 6 months — stated plainly so nobody lowers the bar early).
   Interim reports at n = 20/50 are plumbing/sanity only.
7. Pass bar (all required): after-cost expectancy > 0 with
   month-block bootstrap 95% lower bound > 0; PF > 1.2; ex-best-3
   positive; fill-rate and adverse-selection analysis reported;
   robustness across at least two market regimes. Anything less stays
   UNPROVEN/shadow. Historical 7 closes are a separate pre-cohort and
   are never pooled into the judgement sample.
8. Loser taxonomy (pre-defined, descriptive only): SL hit, time exit
   negative, target-then-reversal (MFE ≥ 1R then closed ≤ 0),
   gap-through-SL, cost-flipped (gross > 0, net ≤ 0). Subgroups
   (RSI2 band, ATR% band, turnover band) descriptive only — no
   subgroup selection into a new rule without fresh pre-registration
   and a new prospective cohort.
9. Data integrity: corporate-action check on every signal symbol
   (unadjusted bars are a known fault, see PR #171); suspect sessions
   flagged, never silently dropped from denominators.

## What would change the verdict

100+ closed filled trades in one frozen cohort meeting the full pass
bar above, verified independently by ChatGPT, then Claude final review,
then Rakesh final approval. Until then: equity swing UNPROVEN, paper
only, no sizing or alert change on accuracy grounds.
