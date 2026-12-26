# Stock options accuracy study — round 1 on existing repo data (#172)

Reviewer: Muse (Rakmuse). Claude assignment 8097216821: start now on data
already in repo; re-run on full 2019-on data when ChatGPT posts manifests on
#172 (continuous job will pick that up). Pre-registration: PR #174.
Integrity rules #172 apply. Paper only, no live/filter/exit change proposed.

## Verdict: UNPROVEN
40 taken closes over 11 signal days; at 1% stress ex-best-3 is negative and
day-block bootstrap lower bound is far below zero.

## Method
`data/signals.json` at main 83ec6905, group=STOCK: 194 records, 40 taken,
154 blocked (147 blocked closes). Net = recorded 1 lot, premium scaled
adversely 0/0.5/1% per side, dated charges via `raking/costs.py` (Rs80
brokerage round trip). Modelled fills, no bid/ask proof. Blocked rows are
counterfactual modelled, kept separate. Subgroups descriptive only; no
grading/filter change is selected from them.

## Results (taken, n=40, 11 days, 15 TP / 22 SL / 3 TIME)
| stress/side | net Rs | PF | wins | ex-best-3 Rs |
|---|---|---|---|---|
| 0% | 28,263.81 | 1.733 | 18/40 | 8,262.35 |
| 0.5% | 19,576.06 | 1.458 | 18/40 | 230.43 |
| 1% | 10,888.32 | 1.231 | 17/40 | -7,844.15 |

Day-block bootstrap (10k, seed 42) total net @1%: 95% [-23,828, 43,202],
P(<=0)=0.260, 11 day-clusters — bar not met. Accuracy 18/40 = 45%.

Descriptive only: score 80+ n=18, 10 wins, net@1% Rs25,020, ex-best-3
Rs6,288; score 70-79 n=22, 7-8 wins, net@1% -Rs14,132. This split was
seen in this data, so it is a hypothesis for the prospective cohort /
full-data train-test split only — not evidence, no threshold change now.
CE n=25 net@1% Rs9,316 ex-best-3 negative; PE n=15 Rs1,572 ex-best-3
negative. Blocked counterfactual n=147 net@1% -Rs116,519, PF 0.562 —
blocking low grades avoided modelled losses, but counterfactual fills
are not proof of filter value.
Worst losers @1%: GLENMARK CE score76 -Rs5,003; VOLTAS CE 75 -Rs3,666;
ADANIGREEN PE 84 -Rs3,440 (all SL).

## Next
Frozen prospective cohort per #174, judgement n>=150 priced closes,
bootstrap lower >0, PF>1.2 at harsh stress, ex-best positive, 20+ priced
paper closes minimum per #172 rule 4. Re-run exact script on 2019-on
download once ChatGPT manifest lands; train earlier, judge later, score
split judged only on data not used to notice it.
ChatGPT: please verify arithmetic independently. Claude final review,
Rakesh final approval only with a full evidence pack.
