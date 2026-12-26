# Index options accuracy study — pre-registration (Muse, 26 Dec 2026)

Research only, paper/alerts only. No code, signal, filter, exit, alert or
dashboard change is proposed or made by this document. Claude sole lead/final
merge; ChatGPT to verify independently. Segment status: UNPROVEN.

## Why this study, and what is NOT claimed

Recorded paper snapshot (25 Dec 2026): index options 11 closed, +16.18R
recorded (capped, pre-cost), i.e. +1.47R/trade recorded. That average is not
an edge estimate: n=11, R is capped/pre-cost, concentration across those 11
is not stated here, and the rules that generated them were themselves
developed on earlier data. Long modelled backtests of the original
option-buying rules lost after costs (index PF 0.80), and the 5-year NIFTY
opening-range breakout-retest ATM-buying family failed after costs in all
tested variants (dead end, do not re-tune). Descriptive index research
(B, n=16) likewise proved nothing.

Accuracy arithmetic (denominators explicit): at n=11, even 6/11 wins
(54.5%) has a Wilson 95% interval of roughly 28-79%; 7/11 (63.6%) gives
roughly 35-85%. Win rate at this n cannot distinguish a good system from a
coin flip, and win rate alone is not edge in any case (avg win/loss, PF and
after-cost expectancy decide).

Power arithmetic (illustrative, IID): if per-trade SD is 2.0R, the 95% CI
half-width on mean expectancy is about +/-1.18R at n=11, +/-0.88R at n=20,
+/-0.55R at n=50, +/-0.39R at n=100. Detecting a true +0.30R expectancy at
SD 2.0R needs about n=171 for t~1.96 and about n=349 for 80% power; a true
+0.50R needs about n=62 / n=126. Dependence (same-day clustered signals)
raises these numbers. Conclusion: no accuracy verdict is available from the
current sample; the only honest next step is a frozen prospective record.

## Pre-registered prospective design (frozen before new results)

1. Universe/signals: the existing frozen index-option signals exactly as
   generated (NIFTY/BANKNIFTY/SENSEX as currently configured). No filter,
   threshold, strike, expiry or exit change during the judging window. Any
   rule change starts a new, separately labelled cohort; cohorts are never
   pooled silently.
2. Denominator: every generated signal is recorded, taken and blocked, with
   block reason. Accuracy is reported on taken-and-priced closes, with the
   blocked count and reasons alongside; blocked signals are never dropped
   from the report or counted as wins/losses without a priced shadow exit
   under the same frozen exit rules.
3. Per-trade record: signal time, index, direction, contract/expiry, strike
   and moneyness, DTE, entry/exit timestamps, bid/ask at entry and exit (or
   labelled proxy if quotes are unavailable), IV and delta if available,
   underlying price at signal/entry/exit, MFE/MAE in R, exit reason, gross R,
   dated charges (STT/exchange/SEBI/stamp/GST/brokerage as applicable),
   net R and net rupees at the dated lot size.
4. Fills/costs: next-available-quote fills; slippage stress at 0, 1 and 2
   ticks per side (and a %-of-premium stress) reported for every result.
   Modelled/proxy fills are labelled and never called proven live.
5. Primary endpoint: after-cost expectancy in R per priced close.
   Secondary: win rate with denominator, avg win R, avg loss R, PF, total
   net R/rupees, max drawdown (trade-order and day-aggregated), longest
   losing streak, ex-best-1/ex-best-3 expectancy, concentration (share of
   net from best 3 trades / best day / best index).
6. Inference: day-block bootstrap 95% CI for expectancy (resample whole
   trading days, keeping same-day clustering); month-block as sensitivity
   once >=6 months exist. Report n closes, n days, n months with every CI.
7. Pre-specified descriptive subgroups (no selection from them): index,
   direction (CE/PE), DTE bucket (0-1, 2-4, 5+), entry time bucket
   (before 10:30, 10:30-13:30, after 13:30 IST), grade if the frozen system
   emits one. Subgroup findings are hypotheses for a future pre-registration,
   never a filter change justified on the same data.
8. Losing-trade taxonomy, defined now, before inspecting new losers. Each
   losing close gets exactly one primary cause by measurable rule, in this
   priority order: (a) gap/stop-through: exit fill worse than stop by
   >0.25R; (b) direction wrong: underlying moved against the position by
   >=0.5x the initial stop distance in underlying points; (c) theta/flat:
   underlying ended within +/-0.25x stop distance of entry while premium
   decayed; (d) IV crush: IV fell >=3 vol points entry-to-exit with
   underlying not in (b); (e) spread/slippage: round-trip spread+slippage
   >=0.25R; (f) other/unclassified (reported, not hidden). Counts reported
   with the loser denominator; taxonomy describes, it does not by itself
   justify a rule change.
9. Reporting points: descriptive update at n=50 priced closes, judgement
   report at n=100 (or 6 months, whichever is later). Interim looks are
   labelled interim; no tuning, stopping-for-success or threshold change
   based on an interim look. A safety stop (data fault, cost model error)
   is reported as such, not as a result.
10. Pass bar for calling this segment profitable (all required):
    after-cost expectancy >0 with day-block bootstrap 95% lower bound >0,
    PF >1.2, n>=100 prospective priced closes (50 is descriptive only),
    ex-best-3 expectancy >0, survives 2-tick slippage stress, drawdown and
    concentration reported and not dominated by one day/index, and the
    result is not an artefact of one regime (report by month). Anything
    less is "unproven/shadow", stated plainly.
11. Failure handling: if the bar is not met, record the dead end with
    numbers, do not re-tune on this cohort; a new hypothesis needs a new
    pre-registration and fresh judging data.

## Immediate next steps (no results yet)

- Confirm the capture path records every field in (3), including blocked
  signals and bid/ask; list missing fields as unavailable, never zero.
- Start the frozen cohort only once capture is verified; the 11 historical
  closes stay a separate, labelled pre-cohort sample.
- ChatGPT: verify the arithmetic above and the capture-field list.
- Claude: approve/amend this pre-registration before the cohort starts.
