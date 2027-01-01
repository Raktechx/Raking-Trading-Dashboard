# Raking the Trader - live strategy rules and change log

This file is the single place that says what is live, with every parameter and how it works.
It is updated in the same session as any change to a strategy. Alerts only: no real orders are placed.

## 1. Equity swing (leader pullback) - `pullback_alerts.py`, runs daily after the close

| Parameter | Live value |
|---|---|
| Stock filter | NSE share, price >= Rs 50, 20-day turnover >= Rs 10 cr, close above 200-day average |
| Leader filter | 6-month return in the top 30% of liquid stocks |
| Market filter | **Off** (`NIFTY_FILTER = False`; no Nifty 50-day-average gate) |
| Trigger | Runtime generates Strong signals only when RSI(2) is below **2**; the RSI(2) 2–5 cohort is a separate research/shadow comparison, not generated or tracked by the current runtime scanner |
| Entry | buy limit **2%** below the signal-day close, valid next trading day only |
| Stop loss | limit - **6 x ATR(14)** (safety stop; 3 ATR until 7 Dec 2026) |
| Target | limit + **2 x ATR(14)** |
| Time exit | close of the **10th** trading day after entry |
| Quantity | **10** shares per trade (dashboard and Telegram) |
| Cost used in tests | 0.30% per round trip |
| Option paper test | F&O stocks only: buy 1 lot of the ATM call (monthly expiry >= 15 trading days away); exit at the stock's SL/TP or the close of day 5 |

How it works: a strong stock (leader and above its 200-day average) has a sharp 1-3 day dip.
A limit order 2% under the close buys only if the dip goes further. The trade then exits at the target,
the stop or day 10, whichever comes first. Telegram sends the signal, the fill, the exit and run errors.

## 2. Index options - `raking/live.py` + `raking/config.py`, runs every 5 min 9:15-15:30

| Parameter | Live value |
|---|---|
| Instruments | NIFTY, BANKNIFTY, SENSEX (ATM option; FinNifty not traded) |
| CE rule | price above VWAP, EMA20 above EMA50, ATM call long build-up + put writing, 9:15-9:30 range high breaks with volume |
| PE rule | mirror image of the CE rule |
| Entry window | **9:35-10:00**, within 3 candles of the range break |
| Stop loss | previous candle low (CE) / high (PE); skipped if wider than 2 ATR |
| Target | **4R** (4 x the risk) |
| Grade | only grade **A** (quality score **80+**) is sent |
| 15-min trend filter | **on** (EMA20/50 on 15-minute candles must agree with the trade) |
| Exit | target, SL or 3:15 PM |
| Min premium | Rs 3 |

## 3. Stock options - same scanner, `STOCKS` block in `raking/config.py`

| Parameter | Live value |
|---|---|
| Universe | top **50** F&O stocks by turnover (`whitelist`) |
| Side | **calls (CE) and puts (PE)** |
| Entry rule | same as index PE rule, entry **9:35-10:00** |
| SL distance | **0.5%-1.5%** of price (index: max 0.8%, unchanged) |
| Strength vs Nifty | stock move from the open minus Nifty move, in the trade direction, at least **1.5%** |
| Target | **3R** |
| Grade | score **80+** only |
| Nifty trend check | **off** (`need_nifty_trend: False`); with/against is still logged |
| Late-move block | off for stocks (big early movers were the best trades) |
| Yesterday's move | skip if the stock rose **> 2.7%** yesterday in the trade direction (`max_prev_day_pct`) |
| 50-day average | skip if the stock is **> 10%** past its 50-day average in the trade direction (`max_vs50_pct`) |
| Volatility | no 20-day realised-volatility cap currently (`max_rv20: None`; removed 18 Dec 2026 after real option-price results showed the blocked trades had a 1.76 profit factor) |
| Nifty opening range | skip if Nifty has broken its 9:15-9:30 range **against** the trade (`block_nifty_or_against`) |

## Latest full backtest: Jan 2022 - Dec 2026 (`run_all2022_research.py`, `data/all2022_research.txt`)

2022-2023 were never used to pick any live setting, so they are a true out-of-sample check.
Option prices are modelled (Black-Scholes, IV = realised vol x 1.15, 0.3% slippage each side, full charges);
the stock list is today's, so old results carry some survivorship bias.

| Strategy (live rule) | Trades/week | PF | 2022 | 2023 | 2024 | 2025 | 2026 | Verdict |
|---|---|---|---|---|---|---|---|---|
| Swing (per-trade % summed) | 1.9 | 2.34 | -24% | +242% | +751% | +197% | +117% | works; keep |
| Index options, ATM per lot | 4.2 | 0.80 | -1.43L | -1.13L | +0.60L | -0.36L | -0.79L | loses after costs |
| Index signal on the index (R) | 4.2 | 1.16 | +6R | -27R | +78R | +26R | +31R | small edge, +0.11R/trade |
| Stock options, ATM per lot | 13.4 | 0.92 | -0.81L | -1.10L | +0.57L | -0.23L | -1.26L | loses after costs |
| Stock futures short (candidate) | 5.8 | 1.42 | +0.93L | +1.14L | +4.93L | +3.62L | +1.16L | profitable every year |

Futures candidate = stock PE signal only when the stock is against the Nifty trend, SL 0.35-1.2%, 4R, entry to 10:00,
traded as a short in the stock future (not live; needs the user's decision).
Swing alternative: limit 3% instead of 2% had no losing year (2022 +15%) but 30% fewer trades and less total profit.

## Option buying research: Jan 2022 - Dec 2026 (`run_optbuy_research.py`, `data/optbuy_research.txt`)

Buying options only (no selling, no spreads). Every setup is also tested in a HARSH case: option bought dearer (IV x 1.30),
sold after a volatility drop (IV x 1.00) and 1.5x the bid-ask spread. Charges include STT 0.15% on options from Apr 2026.

| Setup | Trades/week | Fair option prices | Harsh case | Verdict |
|---|---|---|---|---|
| Intraday stock options (1,296 versions: ATM / ITM / next month, all filters) | 1-13 | none profitable every year | none | no buying edge |
| Intraday ORB on 'stocks in play' (Zarattini 2024; 1,152 versions: 5/15-min range, top 3/5/10 by relative volume, stop 0.05-0.2 ATR, CE/PE, ATM/ITM) | 1-13 | none profitable even in total (best PF 0.82) | none | no buying edge (`run_orb_research.py`) |
| Live stock rule + new filters, CE and PE (`run_sigfeat_research.py`, 43,644 trades) | 5.1 | **+Rs 4.9L, PF 1.26, profitable all 5 years** (2026 only +Rs 3k) | loses | live as alerts: SL 0.8-1.5%, 3R, 1.5%+ stronger than Nifty |
| Swing pullback -> ATM call, exit by day 5 | 0.66 | PF 2.08, profitable all 5 years, ~Rs 5,500/trade | loses (PF 0.76) | best buying setup, not proven: paper test |
| Swing pullback -> ATM call, exit by day 3 | 0.67 | PF 1.87, profitable all 5 years | loses | second best |

## Change log

| Date | Strategy | Change | Why |
|---|---|---|---|
| 2 Dec 2026 | Index + stock options | target 4R, entries to 10:00, 15-min trend off, grade A only, top-50 stock whitelist | 2024-26 backtest |
| 1 Jan 2027 | Equity swing | stop capped at 15% below entry (was 6 ATR only) | offline 2022-26: worst loss -32% -> -16%, avg +2.87% -> +2.57%/trade, PF 2.49 -> 2.17; tighter caps cost more (10%: +2.05%). The 6 ATR stop fired only 2 times in 452 trades |
| 3 Dec 2026 | Stock options | puts only, Nifty trend check off | calls -75R, puts +313R (2024-26) |
| 4 Dec 2026 | Swing | qty fixed at 10 shares | user request |
| 4 Dec 2026 | Swing | RSI(2)<5 -> <3, limit 1% -> 2%, target 3 ATR -> 2 ATR | 576-setup test: +1.75% -> +3.0%/trade, test half +0.6% -> +1.9% |
| 5 Dec 2026 | All | added this file and the 2022-2026 backtest; README corrected (stock options: puts only, top 50, Nifty check off) | keep GitHub docs in step with live rules |
| 5 Dec 2026 | Swing | Telegram + dashboard show an option PAPER TEST for F&O stock signals: 1 lot ATM call (expiry >= 15 trading days), exit at the stock's SL/TP or day-5 close | best buying setup in run_optbuy_research.py; not proven, so paper only |
| 5 Dec 2026 | All | new Telegram look: action first (BUY CALL / BUY PUT / SWING PLAN), app name, grey price box, risk:reward, paper-call reminders on fills and exits | user request; no rule or number changed |
| 5 Dec 2026 | Stock options | tested the best-known public intraday strategy (Opening Range Breakout on high relative-volume stocks) as bought options, 2022-2026: all 1,152 versions lost money | no live change; stock options stay alerts-only, puts only |
| 5 Dec 2026 | Stock options | calls back on (CE+PE); SL 0.8-1.5% (was 0.35-0.8%); target 3R (was 4R); new filter: stock 1.5%+ stronger than Nifty; late-move block off for stocks | sigfeat research 2022-26 at fair option prices: old rule -Rs 2.8L (puts) and -Rs 17L (calls); new rule +Rs 4.9L, every year positive |
| 7 Dec 2026 | Stock options | SL min 0.9%; skip if yesterday > +2.7%, > 10% past 50-day avg, or Nifty broke its range against the trade | sigfeat_research (chosen on 2022-24, checked on 2025-26): test avg per lot Rs 196 -> Rs 715, PF 1.10 -> 1.35, 409 -> 151 trades. No historical OI in that test; harsh option pricing still loses, so use limit orders |
| 9 Dec 2026 | Stock options | SL min 0.9% -> 0.5% | stkfilter_research with REAL Upstox option prices (Oct 2024-Nov 2026): +Rs 80k vs +Rs 30k, better in both periods. Index filters re-checked with real prices (idxfilter_research): unchanged |
| 7 Dec 2026 | Stock options | skip stocks with 20-day volatility > 55% | option buying 2022-26: every year positive at fair pricing, Rs 4.25L -> 4.50L with 85 fewer trades, harsh-pricing loss halved |
| 7 Dec 2026 | Index options | trade only days whose 9:15-9:30 range is >= 0.43 x the 14-day daily ATR | run_idxfeat_research: bought ATM option 4R to 10:00 2022-26 -Rs 2.91L -> +Rs 0.17L (2025-26 -1.09L -> +0.35L). Still loses in 2022-23 and under harsh pricing: the live OI/volume/grade checks must add the rest |
| 7 Dec 2026 | Index options | 15-min trend filter back ON for indexes | run_idxdeep_research (bar-by-bar option pricing from India VIX): with the wide-range filter -Rs 4k (280 trades) -> +Rs 50k (203), 2025-26 +54k, all 3 indexes positive, max drawdown -79k -> -52k. Exits, strikes, expiry, longer opening ranges tested: no meaningful gain |
| 7 Dec 2026 | Swing | stop loss 3 ATR -> 6 ATR | run_swingdeep_research on 1,236 shares 2022-26 (first test incl. 2022): +2.74% -> +3.31%/trade 2022-24, +1.72% -> +1.93% 2025-26, 2022 turns positive, profit factor 2.05 -> 2.50. Entry filters, holds, targets and other exits tested: no gain in both periods |
| 18 Dec 2026 | Stock options | removed the 20-day volatility cap | the 22 trades it blocked had a 1.76 profit factor with real option prices; the filter had been selected using an expensive-option model (`edge_research.txt`) |
| 23 Dec 2026 | Swing documentation | corrected current baseline to Strong RSI(2)<2 and turnover >= Rs 10 cr; RSI(2)<5 remains shadow-only | match Claude's frozen runtime baseline; historical research cohorts are not reclassified |
