# Stock options accuracy study — pre-registration (research only)

Author: Muse (Rakmuse), 26 Dec 2026. Workflow (Rakesh): Muse + ChatGPT
work first and post all research on GitHub; Claude final review; Rakesh
final approval. Paper only. No signal/filter/exit/alert change in this PR.

## Verdict so far: UNPROVEN
Recorded taken stock-option closes: 40, +7.98R capped/pre-cost, 18/40 wins
(45.0%). Wilson 95% interval for win rate: 30.7-60.2% — accuracy is not
measured yet, and win rate alone is not edge (avg win/loss, PF and
after-cost expectancy decide). Prior Strong-tier gross CI crosses zero,
prospective priced n=0.

## Power (per-trade SD scenarios, expectancy R)
CI half-width at n=40/100/150/200: SD 1.5R -> 0.47/0.29/0.24/0.21R;
SD 2R -> 0.62/0.39/0.32/0.28R; SD 2.5R -> 0.78/0.49/0.40/0.35R.
Detecting true +0.30R (t~1.96 / 80% power): n=97/197 at SD 1.5R,
171/349 at SD 2R, 267/546 at SD 2.5R. Detecting +0.20R needs roughly
2.25x those counts. Judgement therefore at n>=150 prospective priced
closes minimum, and only called proven if the full bar below passes;
n=150 with CI crossing zero = still unproven, keep collecting.

## Frozen prospective cohort (pre-registered before results)
- Signals frozen as-is; every signal recorded incl. blocked + reason,
  tier (Strong/Average/Weak), grade/score, underlying, CE/PE, strike,
  expiry/DTE, entry bid/ask + mid, exit bid/ask, timestamps, lot size.
- Fills: entry at ask, exit at bid (next available quote); dated Indian
  charges; slippage stress 0/1/2 ticks per side. Unpriced/unfilled kept
  in denominator with reason, never dropped silently.
- Primary endpoint: after-cost expectancy R (risk = premium at risk,
  defined before cohort start). Secondary: PF, win rate with Wilson CI,
  avg win/loss R, max drawdown R, losing streak, ex-best-3, concentration
  by symbol/month, day-block bootstrap 95% CI.
- Pre-defined loser taxonomy: direction wrong / theta-flat / IV crush /
  spread-cost / gap-through / other. Subgroups (tier, CE/PE, DTE, grade)
  descriptive only — no selection/tuning from them in this cohort.
- Historical 40 closes = separate pre-cohort sample, never pooled.

## Pass bar (all required, per segment)
Expectancy >0 after costs with day-block bootstrap 95% lower bound >0,
PF >1.2, ex-best-3 >0, survives 1-tick stress, acceptable drawdown,
no single symbol/month concentration dominating. Then evidence pack to
Claude final review, Rakesh final approval before any live step.
Failed bar = plainly unproven, dead-end/next hypothesis, no re-tuning
on judging data.
