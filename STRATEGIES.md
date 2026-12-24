# Paper strategy reference and research evidence

**Paper only.** This reference describes what the checked-in scanner and paper
models do, not a recommendation, a verified executable edge, or authorization
to place any order. Only long call (CE) and long put (PE) options, and long
equity swing records, are in scope. Closing a long option is not short option
selling. There are no futures short signals, option writing strategies,
crypto or commodity strategies in this work. Futures and opposite-side OI
are indicator inputs, not positions. The current rule version is
`2026-12-21a` in [config.py](raking/config.py); old data may have different or
unknown versions. [STRATEGY.md](STRATEGY.md) is preserved as historical rules
and change log; this reference clarifies runtime behavior and current review
evidence without changing it.

The master work order adds documentation, evidence metadata, validation,
offline studies and staging presentation. It does not authorize strategy
promotion or switching the live dashboard. The current runtime, staging
projections and proposed prospective shadows are separate things.

## 1. Intraday index and stock option breakouts

Sources: [config](raking/config.py), [strategy](raking/strategy.py),
[data](raking/data.py), [live scanner](raking/live.py),
[contract checks](raking/contracts.py).

| Parameter | Index options | Stock options |
| --- | --- | --- |
| Universe | NIFTY, BANKNIFTY, SENSEX | NSE F&O, configured 50-symbol turnover whitelist |
| Instrument direction | Long CE or PE | Long CE or PE |
| Bar interval | 5 minutes | 5 minutes |
| Opening range (OR), IST | 09:15–09:30, minimum 3 closed bars | Same |
| Closed-candle entry window, IST | 09:35–10:00 inclusive (code starts strictly after 09:30) | Same |
| Trend | VWAP and EMA20/EMA50 aligned; EMA60/150 on 5-minute bars is the existing 15-minute trend proxy | VWAP and EMA20/EMA50 aligned; higher-timeframe filter off |
| Range break | Closed beyond range, last inside at most 3 candles earlier | Same |
| Volume filter | Greater than previous 20-bar average | Same |
| ATM long build-up | Positive premium change and at least 1% OI increase over 3 candles | Same |
| Opposite-side writing context | ATM + 2 strikes, combined OI at least 1% higher and summed premium lower over 3 candles | Same |
| Initial underlying stop | Previous candle low (CE) or high (PE), positive risk and no more than 2 ATR before floor | Same |
| Minimum underlying stop floor | Greater of 0.6 intraday ATR(14) and 0.15% of entry | Same |
| Additional underlying risk percentage gate | At most 0.8% | 0.5%–1.5% |
| Underlying reward-to-risk target | 4R | 3R |
| Grade gate | Score ≥80 (A); missing score blocked | Same |
| Premium and contract | ATM, recorded premium below ₹3 rejected; skip expiry day | Same base method |
| Size | One contract lot | One contract lot |
| Same-day base exit | Underlying SL/TP, observed option premium SL/TP, or 15:15 | Same |
| Freshness and record caps | Latest closed candle, configured 10 minutes; 50 unblocked per group/day, 10 per instrument, 3 recorded blocked per instrument/day | Same |

CE checks require close above VWAP, fast EMA above slow EMA and breakout
above OR high; PE mirrors these conditions below VWAP and OR low. Writing is
only a confirmation from observed premiums and OI; it is not an instruction
to write options. Missing OI strike data fails strict confirmation. The
price-only backtest pathway that bypasses OI is not equivalent to this scanner.

VWAP uses cumulative daily typical price `(high+low+close)/3` weighted by
nonnegative volume; EMA uses `adjust=False`; intraday ATR is exponentially
smoothed true range with alpha 1/14. The option entry is the recorded ATM
premium; ATM selection uses spot with listed strikes and expiry. Underlying
entry/stop/target are rounded to ₹0.05. The base option premium distance is
`max(delta * underlying risk, 0.12 * premium)`; initial assumed delta 0.5,
with a usable live delta clipped to 0.2–0.9. Option stop is premium minus this
distance (minimum ₹0.05), and option target premium plus the same distance
times the underlying reward-risk parameter. These are modeled levels, not
execution promises. Missing premium is unknown, not zero. Base simulated
same-candle SL and TP collisions resolve SL first. The 5-minute candle
path and minute premium checks record paper outcomes; they do not execute or
confirm an order. The scanner's regular session is 09:15–15:30 IST, intersected
with known exchange restrictions; the 15:15 time exit remains unchanged.

Index-only context: opening range width divided by daily ATR(14) must be
at least 0.43 when that evidence exists. Width ≥0.6 is a descriptive Strong
label; VIX below 13 is a descriptive context warning, not an additional
blocking/sizing rule. Unknown OR-width evidence does not create a block under
the existing rules.

Stock-only context: initial candidate ranking uses quotes past OR and on the
correct side of VWAP, at most 3% beyond the break; the full scan applies the
50-symbol whitelist, configured candidate limit 999 and 150-second budget for
new stocks (open positions processed first). Relative strength is the signed
stock move from open minus Nifty move at the signal time, required ≥1.5% and
missing strength blocks. Skip prior-day move >2.7% or distance past SMA50 >10%
in the trade direction, or Nifty OR broken against the side where the context
exists. No 20-day realized-volatility cap; no mandatory Nifty trend-alignment
gate (alignment still logged/scored). The configured late-move percentage
thresholds are 99, effectively disabled for ordinary stock moves. The stock
OHLC context uses only preceding daily close evidence.

The existing pullback setup is evaluated for checklist/backtest: earlier OR
break, a current/prior candle touch within 0.3 ATR of VWAP/EMA20 and directional
bounce, plus usual trend/volume/OI checks. It is **not** enabled for live
signals (`pullback_enabled=True`, `pullback_live=False`).

One unblocked open record per instrument and existing deduplication/caps are
preserved. The configured optional breakeven stop, max daily losing trades,
daily loss in R and max open-trades gates are off (zero); skipped-entry window
is None. The new [paper risk display](docs/research/paper-risk-display.md) is
information only, with no enforcement, order hook, sizing or trading cap.

### Stock-option tiers and existing alternate outcomes

[Tier classification](raking/tier.py) is not the letter grade. It uses
underlying SL% rounded to two decimals and weekday DTE (not an independently
verified exchange-holiday count):

| Tier | Configured classification |
| --- | --- |
| Strong | DTE 10–20 inclusive and SL ≥0.85% |
| Average | DTE 10–20 inclusive and 0.70% ≤ SL <0.85% |
| Weak | Outside these ranges or missing required inputs |

Entry alerts for Weak stock signals and blocked records are disabled. A Weak
record may still have a legacy result notification if it was not blocked;
none of these prove delivery or fill. The existing tier alert can display the
listed option two strikes ITM (lower strike CE, higher strike PE) if available;
otherwise the base record remains distinct. It uses one lot, not half-size.
The tier tracker `t_*` follows stock SL/3R or next trading day's 15:15 close,
with paper exit premium sourced from quote/candle or estimate (0.7 delta,
floor ₹0.05), no extra slippage proxy in its legacy calculation. This is not
the base ATM same-session ledger. There are also existing `h2_*` (hold to the
second day after signal) and `alt_*` (previous option-candle low stop,
premium-based target/time exit) tests. None supplies confirmed fills; the
master ledger deliberately does not pool them or interpret the legacy
`t_pnl`/`h2_pnl`/alternate result as comparable same-session modeled net.
See [tiertrack](raking/tiertrack.py), [hold2](raking/hold2.py),
[formatter](raking/telegram_format.py).

## 2. Quality score and letter grade

The existing code computes each weighted, clipped fraction (`clip(x)` =
min(1,max(0,x))), rounds each weighted result to one decimal, then rounds
the sum to an integer. Weights total 100. Calibration comes from
[config](raking/config.py) and [quality.py](raking/quality.py). A ≥80,
B 65–79, C 40–64, D 0–39; missing score remains None and blocks an alert.
A letter grade is not a probability or evidence of profit.

| Component | Weight | Fraction / calibration |
| --- | ---: | --- |
| Trend strength | 15 | Half clipped absolute VWAP distance/ATR, half clipped EMA gap/(0.5 ATR); multiply by 0.5 if VWAP distance >3 ATR |
| Breakout candle | 15 | Half directional candle body/range (wrong colour = 0), half close's directional location in range |
| Volume | 10 | (volume/average − 1)/1.5, clipped |
| OI build-up | 15 | Half clipped ATM OI change %/5 + half clipped opposite-side writing OI change %/5; if both missing neutral 0.5 |
| PCR | 10 | Half clipped level, (PCR−0.7)/0.6 for CE or (1.3−PCR)/0.6 for PE, and half directionally improving PCR indicator |
| Room to OI wall | 15 | Distance to maximum-OI strike on the relevant side among nearest 10 directional strikes divided by 2× underlying risk |
| Option IV | 10 | For index with VIX, (1.5−IV/VIX)/0.4; else (70−IV)/35 |
| India VIX | 5 | 1 for 11–20 inclusive; 0.5 below 11 or above 20 through 25; 0 above 25 |
| Market alignment | 5 | Fraction of other index biases agreeing with side (stocks use Nifty when present) |

Unavailable option chain/PCR/IV/wall, market context or VIX receives neutral
half-weight according to the existing scorer. Positive/negative notes use
fraction ≥0.7 / ≤0.3 where supplied (up to 3 of each); they are explanatory,
not a new gate. Missing information in individual inputs does not equate
to a missing overall score. Missing source data and incomplete candles
are shown separately from failed recorded conditions.

The new signal metadata `strategy_id`/`strategy`/`conditions` are
provenance only. IDs newly emitted by these functions are
`index-option-breakout`, `stock-option-breakout` (or corresponding
`-pullback` for that setup where evaluated) and
`swing-rsi2-pullback`. Prior records with no explicit identity remain
unknown; do not infer strategy from name, setup or rule version, and never
backfill signal-time evidence from today's prices.

## 3. Equity swing leader pullback (daily, paper)

Source: [pullback_alerts.py](pullback_alerts.py),
[research indicators](run_pullback_research.py).

| Parameter | Runtime |
| --- | --- |
| Universe | NSE equity in loaded universe, close ≥₹50; trailing 20-session average close × volume ≥₹10 crore |
| Trend and leadership | Close > SMA200, 126-session return in top 30% of eligible universe |
| Market SMA50 gate | Off (`NIFTY_FILTER=False`) |
| Trigger | Raw RSI(2) <2 only; no RSI2 2–5 production cohort |
| Entry | Signal close ×0.98 limit, next session only, no existing pending/open symbol |
| Stop / target | Limit −6× daily ATR(14) / limit +2× ATR(14); daily ATR simple 14-day true range average |
| Data sanity | Positive prices, stop < limit < target, ATR positive and ATR% ≤8%; older valid pending orders' historical distances honored |
| Time exit | Close of tenth observed trading day after entry |
| Quantity | 10 shares |
| Legacy cost assumption | 0.30% round trip proxy, not verified equity charges |

The paper model records a next-session entry at min(open, limit) when the
daily low reaches the limit; missing/nontrading bar lapses and a limit never
touched is not filled. Same-day stop is recognized, same-day target is not
assumed. Subsequent stops are checked before targets, with gap opens used
where the model detects them, then the time exit. Daily high/low cannot verify
fill order, executable spread or an actual brokerage trade. Telegram labels
and historical `BOUGHT`/`SOLD` state describe modeled records only. Strong
runtime candidate mask uses raw RSI2 below 2; stored RSI2 is rounded to one
decimal, so values near 1.95 can display the boundary 2.0. That is a known
presentation/evidence limitation, not a new eligibility rule.

The existing separate F&O swing call idea is paper-only: the nearest listed
call strike to the equity limit, earliest eligible expiry with ≥15 weekdays
left, one lot, underlying SL/TP or fifth-day close. Premium suggestions can be
estimates, not fills; no verified option-leg outcome is represented in the
equity study. It is not an equity delivery net estimate or a promoted option
strategy.

## 4. Date-aware paper charges, lots and realized results

The authoritative repository model is [costs.py](raking/costs.py) (WP1/PR
[#61](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/61), WP9
[#56](https://github.com/Raktechx/Raking-Trading-Dashboard/issues/56)); the
master ledger and option study share the same-session calculation. The
following are **modeled repository rates**, not a new broker quotation or
verified actual fee invoice.

Let recorded entry E, exit X, stop S, contract lot L, adverse slippage
fraction s (0, 0.005, 0.01). Let adjusted buy B=E(1+s), sell A=X(1−s).
Gross INR=(X−E)L; adverse slippage INR=gross−(A−B)L; net INR=(A−B)L−fees;
net R=net INR/((E−S)L) with positive initial *option* risk. Default ledger s
is 0.005 each side, not 0.5% round trip. Fees apply to adjusted prices using
the recorded same-session trade date:

| Item | Modeled amount |
| --- | --- |
| Brokerage | ₹80 round trip (conservative model; not actual broker invoice) |
| STT (sell premium) | 0.0625% before Oct 1, 2024; 0.10% from that date; 0.15% from Apr 1, 2026 |
| NSE exchange (total premium turnover) | 0.05% before Oct 1, 2024; 0.03503% from then; 0.0355299% from Mar 1, 2026 |
| BSE SENSEX exchange (total premium turnover) | 0.0325% Oct 1, 2024–Dec 31, 2026; 0.0355% from Jan 1, 2027; earlier rate unavailable |
| Stamp duty (buy premium) | 0.003% × BL |
| SEBI fee (total premium turnover) | 0.0001% × (A+B)L |
| GST | 18% of brokerage + exchange + SEBI |

STT uses AL, exchange uses (A+B)L; the fees sum includes the six applicable components.
Lot history is selected by **contract expiry**, not signal day: NIFTY 65
and BANKNIFTY 30 from Jan 2026 expiries, SENSEX 20 from Jan 2025 expiries and
25 from Jan 2027 onward. Live index contract mismatch or absence of dated
lot evidence is not guessed. Recorded legacy stock lots are used in the
paper study without claiming independent historical lot verification.
Equity gross may be computed for 10 shares; dated equity delivery charges
are not verified in the repository, so equity verified net remains null.
The older swing proxy is explicitly not verified net.

Only complete, valid same-session base outcomes are modeled with net costs.
Unknown/incomplete/contradictory time, amount, lot or risk is withheld
rather than imputed; open and pending remain distinct. Blocked
counterfactuals, unblocked recorded and unknown cohorts are separate.
Unblocked does not mean sent, filled or bought. Realized ordered curves
are not capital balances or mark-to-market performance; simultaneous
closes are grouped and unobservable MFE/MAE unavailable. See
[PAPER_LEDGER.md](docs/PAPER_LEDGER.md) and
[paper-risk display](docs/research/paper-risk-display.md).

## 5. Master research evidence and review gates (WP-C)

The frozen offline train interval is Nov 16–Dec 10, 2026; independent held-out
starts Dec 11. The [option study](docs/research/master-options.md) analyzed
211 recorded signals through Dec 24 (203 priced closed). At 0.5% adverse
slippage per side, these are baseline group/cohort aggregates, **not
realized profits**:

| Split | Group/cohort | Priced closed n | Modeled net INR | Mean net R | 95% CI mean net R |
| --- | --- | ---: | ---: | ---: | --- |
| Train | Stock unblocked | 40 | 19,576.06 | 0.07 | −0.408 to 0.452 |
| Train | Index unblocked | 8 | 20,019.66 | 1.08 | insufficient |
| Train | Stock blocked | 126 | −47,617.14 | −0.22 | −0.723 to 0.184 |
| Train | Index blocked | 4 | 11,713.76 | 1.91 | insufficient |
| Held-out | Stock unblocked | 0 | unavailable | unavailable | insufficient |
| Held-out | Index unblocked | 3 | 6,539.78 | 2.19 | insufficient |
| Held-out | Stock blocked | 21 | −34,612.58 | −0.86 | −1.139 to −0.172 |
| Held-out | Index blocked | 1 | −2,707.37 | −1.23 | insufficient |

The study compares predeclared score 60/65/70/75/80 cuts, represented grades
and groups, and available context fields (time, OI/volume proxies, VIX and
recorded Nifty alignment), without optimizing live rules. Option confidence
intervals use 1,000 deterministic signal-day-block resamples with ≥20
priced closures and ≥2 days; smaller cells are descriptive. Reported PF,
win rate, ordered drawdown and uncertainty coverage are in
[master-options.csv](docs/research/master-options.csv). Mixed/unknown rules
versions, sparse VIX (5/211), no spread (0/211), old missing strategy IDs
(0/211), incomplete attempted-session history and no independently proven
fills prevent causal claims or full counterfactual OR/VWAP/EMA/expiry/strike
replays. No trade on record is not evidence a scanner operated or that a
quiet day had zero qualifying setups. No held-out unblocked stock result
exists; three held-out unblocked index closures are insufficient. **No
positive edge has been established for promotion.**

The separate [swing shadow study](docs/research/master-swing.md) uses the
daily archive through Dec 18 and cannot replay point-in-time constituents or
verify execution. Frozen baseline and SMA50 trend/₹25cr liquidity/5-day hold
shadows use 10 shares, fixed train and held-out windows, boundary censoring
and 0/0.5/1% slippage each side. Baseline train 10 closures (48 eligible, 37
attempted), at zero slippage gross ₹4,459.90 and unverified legacy proxy
₹4,269.88; held-out 7 attempts, zero closed, 6 not filled and 1 unresolved.
Trend, liquidity, holding variants had train closures 10, 6, 11 respectively
and none held-out. All fall below 20 closed; CI/rate/PF/drawdown unavailable
in these cells. The protocol uses 2,000 signal-day resamples when eligible.
Verified equity net is unavailable for every variant. The distinct stored
swing state audit observed 1 pending, 5 open, 7 closed; it is not pooled with
simulated archive results. See [master-swing.csv](docs/research/master-swing.csv).

[Weekly walk-forward report](docs/research/weekly.md) (WP-C8) records the
exact source provenance and aggregate coverage. The [prospective shadow
protocol](docs/research/shadow-protocol.md) (WP-C7) prespecifies OR, VWAP/EMA,
expiry, ATM and swing variants; these are candidates, not newly active
strategies. No prospective sessions, orders or promotions are claimed.
A review guard requires at least 10 actually observed sessions, 20 closed
records, complete session-report/cost evidence and a positive deterministic
day-block 95% lower bound for mean net rupees per observed session at
all three slippage settings. This is a screen, not automatic approval or
evidence of an edge. Muse independently verifies actual source artifacts and
results; Claude's review and owner authority precede any change. No future
settings or production switch are authorized by this document.

Work packages: [master order](MASTER_WORK_ORDER.md), [issue #118](https://github.com/Raktechx/Raking-Trading-Dashboard/issues/118),
[WP-A PR #119](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/119),
[WP-B PR #120](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/120),
[WP-C PR #121](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/121),
[WP-D PR #122](https://github.com/Raktechx/Raking-Trading-Dashboard/pull/122).

## Supplemental quiet-day diagnostics and recorded index checklist

[Actual spot-price archive diagnostics](docs/research/index-quiet-days.md) use the frozen November 16–December 10 train and December 11+ holdout. The archive contains 14 observed training index-days each, only three with known prior ATR; at 0.43 each has two below threshold. No held-out observations are available. Spot EMA/OR price diagnostics are not exact futures VWAP/volume/OI or option ATM/expiry tests; no net or edge is computed from these price-only observations. The stage v3 separately displays the actual latest recorded index condition evidence (36 checks at 11:10 IST, six met and thirty not met, stale). The recorded gate result is preserved even though displayed ATR ratio is rounded. Do not infer no-signal opportunities beyond the recorded scan or promote a candidate.

## Phase 2 paper-only research

[Shadow studies](docs/PHASE2_SHADOW.md) classify prior observed complete sessions and separate exploratory costed option/liquidity/expiry/swing cells from recorded strategy decisions. A missing exposure, incomplete history, unknown fee/mark or thin sample is explicitly unavailable/insufficient. [Replay lab](docs/PHASE2_LAB.md) applies 0/0.5/1% adverse slippage only to actual recorded premium observations, fixed 16 Nov–10 Dec train and 11 Dec onward holdout. These are not live filters, recommendations, execution or verified edge. Prospective ≥10 trading sessions and ≥20 priced closes, net lower CI >0 and independent approvals remain prerequisites to any promotion. Options buying only, paper only, existing one-lot/10-share and alert rules remain unchanged.
