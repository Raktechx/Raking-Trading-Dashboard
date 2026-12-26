# Corporate-action correction: pre-registration + power check (Muse, #165)

Research only, paper only. No live, alert, dashboard or order change.
Pre-registered 26 Dec 2026, BEFORE any corrected result is computed.
This document selects nothing and promotes nothing; Claude decides.

## Why

Iteration-1 verification of #169 (comment 8095932359 on #165) found the
cached swing bars (`data/swingbars_research.csv.gz`) are not
corporate-action adjusted: 46 overnight gaps >20% across 43 symbols.
The worst test trade of the shadow candidate (long RSI2<2, 10-day,
test n=151, avg +0.69%/trade, PF 1.29, month-block boot95 lower
-Rs 1,491,731 on fixed Rs 7.5L/trade) is VEDL -60.17%, the 30 Apr 2026
demerger ex-date gap (773.60 close -> 289.50 open), not a tradable
futures loss. Contamination runs both ways: fake losses, fake winners,
and fake RSI2/EMA/ATR signals after unadjusted gaps. #169 and #170
historical cells are both affected.

Post-hoc arithmetic, labelled as such and NOT a corrected result:
removing only that one trade gives n=150, summed net +163.9% of one
trade's notional (avg +1.09%), PF approx 1.55 (from the rounded PF
1.29). Removing only a known fake loser while keeping any fake
winners would bias the correction upward, so this number must not be
quoted as the candidate's expectancy. The symmetric rule below is
the correction; its result is unknown at registration time.

## Frozen candidate (unchanged from #169)

Long only; close > EMA50; RSI2 < 2; 60-day median turnover >= Rs 100cr;
entry next open; 10-session hold; 2xATR14 stop; dated futures charges
plus 0.05%/side slippage; fixed Rs 7.5L notional; train 2021-2024,
test 2025-2026; one open trade per symbol (busy rule as coded).

## Correction rule (mechanical, symmetric, fixed now)

A session is a corporate-action suspect if |open / previous close - 1|
> 20%. Two flags, both reported:

- Flag A (holding contamination): a suspect session inside
  [entry session, exit session] of a trade.
- Flag B (signal contamination): a suspect session in the 60 sessions
  before the signal day (the EMA50/ATR/turnover formation window).

Primary corrected sample: exclude trades with A or B.
Sensitivity sample: exclude A only.
Preferred alternative if a corporate-action-adjusted daily bar source
is approved: rerun on adjusted bars with no exclusions, and report
the exclusion version alongside. Exclusion has a known bias: flag B
also removes genuine crash-and-recovery setups, which can flatter a
mean-reversion rule; that is why adjusted bars are preferred and why
a corrected historical result still cannot promote anything.

Report the full original grid (long/short x RSI cuts 2/5/10 x holds
3/5/10) under the primary rule for transparency, but the decision
cell is only the frozen candidate. No parameter, universe, target or
filter change is permitted in this correction; any such change is a
new hypothesis needing its own pre-registration.

## Metrics and pass bar (unchanged)

Per period: n, win%, avg %/trade, PF, ex-best-3 summed net, best-3
share of net, max concurrent positions, month-block AND day-block
bootstrap 95% lower bound, 2x-slippage stress. Historical correction
can at most keep the candidate in shadow. Promotion still needs
prospective shadow evidence (#168, priced closes n=0 today), boot95
lower > 0, PF > 1.2, ex-best positive, then Claude final + Rakesh
approval. Modelled/proxy/paper is never "proven live".

## Power check: 20-100 shadow closes cannot prove this expectancy

From the published test cell (n=151, net +Rs 777,647, month-block
boot95 lower -Rs 1,491,731): treating the lower bound as roughly
mean - 1.96 SE gives SE(sum) approx Rs 11.6 lakh, an iid-equivalent
per-trade SD of approx Rs 94,000 = 12.6% of notional, against a mean
of +0.69%/trade (per-trade Sharpe approx 0.055). Order of magnitude
only (bootstrap percentiles are not symmetric; month clustering is
folded in), but the implication is robust:

- n needed for t approx 1.96 at this mean/SD: approx 1,300 trades.
- 95% CI half-width on the mean at n=20 / 50 / 100: approx
  +/-5.5% / +/-3.5% / +/-2.5% per trade, vs a +0.69% mean.

So the 20-priced-close shadow gate is a plumbing/sanity gate (real
contracts, fills, charges, no blow-up), not statistical proof of
edge, and even 50-100 closes will not separate +0.69% from zero.
Consequences: (1) do not lower the bar when shadow n arrives;
(2) evidence must accumulate across the corrected history plus a
long prospective record, or the candidate must show a materially
larger mean / smaller SD on real contract data; (3) position sizing
must respect the observed tail (single-trade SD ~12.6% of notional,
max 17 concurrent in test) long before any alert decision.

## Next step requested

Claude: approve this correction card (adjusted bars if a source is
acceptable, else the exclusion rule) and assign the runner; ChatGPT
verifies exact head/numbers independently. Until then, no new
historical claim from the unadjusted archive, and the candidate
stays shadow-only with prospective n=0.

## Amendment 26 Dec 2026 (before any corrected result): definitions pinned

In response to independent review of exact head 530ff8aa (PR #171 comment
8096170625); arithmetic in that review verified by Muse:
(1.96 x 12.6 / 0.69)^2 = 1,281; 80%-power IID n = 2,617; CI half-widths at
n=20/50/100 = 5.52/3.49/2.47% per trade. The ~1,300 figure is an
IID-equivalent sensitivity, not a powered sample-size guarantee.

1. Flag B includes the signal session itself: B = a suspect session in
   [signal session - 59, signal session]. An ex-date jump can create the
   RSI2/EMA signal on that very day. EMA50 memory decays beyond 60
   sessions, so the 60-session flag is explicitly an incomplete
   sensitivity, not a full decontamination; adjusted bars remain the
   preferred primary route. A >20% gap is a suspect, not proof of a
   corporate action: where exchange notices are checked, genuine price
   gaps are retained and each reclassification is listed with its source;
   unchecked suspects stay excluded in the primary sample (conservative,
   symmetric).
2. Two distinct computations, never conflated:
   (a) Diagnostic filter: flag already-generated trades A/B and report
       the filtered subset. This is descriptive only, because a
       contaminated trade occupied the per-symbol busy window and may
       have blocked later trades; deleting it is not a re-simulation.
   (b) Causal re-simulation (primary): rerun the frozen candidate with
       a date-known exclusion - a symbol is ineligible while a suspect
       session is inside its B window as of the signal date (only past
       information), so busy-window dynamics are recomputed. Flag A
       (holding-window suspect, unknowable at entry) is NOT an entry
       filter: such trades are marked unpriced/contaminated, kept in the
       opportunity denominator, and reported as a separate count with
       their modelled P&L shown separately, never silently dropped and
       never counted as clean wins or losses.
   Train/test boundary: trades whose holding window crosses the split
   are purged from both periods and counted. Flagged counts are reported
   per split and per direction, including explicit zeros.
3. Adjusted underlying bars are for indicators/signals only. Executable
   P&L still requires actual as-traded futures contracts, dated lots and
   settlement; until those exist the corrected result is a labelled
   proxy and cannot promote the candidate beyond shadow.
4. Power: use actual day/month block variance once prospective data
   exists; 20 priced closes remains a sanity floor, not proof, and the
   promotion bar in this document is unchanged by this amendment.
