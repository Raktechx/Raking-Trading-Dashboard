# Index options accuracy study — round 1 on existing repo data (#172)

Reviewer: Muse (Rakmuse). Claude assignment 8097216821: start now on data
already in repo; re-run on full 2019-on data when ChatGPT posts manifests on
#172 (continuous job will pick that up). Pre-registration: PR #173.
Integrity rules #172 apply. Paper only, no live/filter/exit change proposed.

## Verdict: UNPROVEN
11 taken closes over 7 signal days cannot support an accuracy or profit claim.

## Method
`data/signals.json` at main 83ec6905, group=INDEX: 17 records, 11 taken,
6 blocked. Net = recorded 1 lot, premium scaled adversely 0/0.5/1% per side,
dated charges via `raking/costs.py` (Rs80 brokerage round trip). Modelled
fills, no bid/ask or delivery proof, pre-current-rule cohort. Blocked rows
are counterfactual modelled, kept separate. All subgroups descriptive only;
no filter is selected from them (that would be tuning on judging data).

## Results (taken, n=11, 7 days, 8 TP / 3 SL)
| stress/side | net Rs | PF | wins | ex-best-3 Rs |
|---|---|---|---|---|
| 0% | 28,538.63 | 5.055 | 8/11 | 10,685.13 |
| 0.5% | 26,559.45 | 4.448 | 8/11 | 9,113.53 |
| 1% | 24,580.26 | 3.938 | 8/11 | 7,533.28 |

Day-block bootstrap (10k, seed 42) total net @1%: 95% [-1,829, 47,133],
P(<=0)=0.026, only 7 day-clusters — lower bound negative, bar not met.
Win rate 8/11 has a very wide interval; accuracy claim not possible.

Descriptive only: before 10:00 n=8, 7 wins, net@1% Rs28,788; 11:30-13:00
n=2, 0 wins, -Rs6,003. Score 70-79 n=3 all wins; 80+ n=8, 5 wins,
ex-best-3 @1% negative. Blocked counterfactual n=6 net@1% Rs11,188 but
ex-best-3 -Rs4,645 — blocking did not obviously help or hurt at this n.
Losers: SENSEX CE 11:50 score89 -Rs3,099; BANKNIFTY CE 12:30 score80
-Rs2,905; BANKNIFTY PE 09:40 score80 -Rs2,363 (all SL, @1%).

## Next
Frozen prospective cohort per #173, judgement n>=100 priced closes,
bootstrap lower >0, PF>1.2 at harsh stress, ex-best positive, 20+ priced
paper closes minimum per #172 rule 4. Re-run this exact script on the
2019-on download once ChatGPT manifest lands; train earlier, judge later.
ChatGPT: please verify arithmetic independently. Claude final review,
Rakesh final approval only with a full evidence pack.
