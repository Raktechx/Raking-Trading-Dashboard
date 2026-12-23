# Strategy notes (hand-written; LIVE.md is auto-generated and overwritten by the bot)

## Stock option tiers (15 Dec 2026)
Every stock option alert now shows **⬆️ Strong**, **↗️ Average** or **➡️ Weak** and names the option to buy: **2 strikes in-the-money**,
sold at the next trading day's 15:15 close unless the stock hits its stop / 3R target first.
- Strong: stock SL >= 0.85% away and 10-20 trading days to expiry (changed 16 Dec from 12-18; real-price test: win 55%, profit factor 3.9, 58 trades)
- Average: SL >= 0.7% and 10-20 days (12-18 days: win 45%, profit factor 2.4, 105 trades)
- Weak: everything else that passed the live filters - skip it
Held-out check: win 48%, PF 2.8 on 69 trades. Paper test 6-8 weeks. Result tracking in the dashboard still follows the old
same-day ATM method; the tier and the in-the-money option are stored on each signal (`tier`, `itm_option`, `itm_premium`).
Settings: `config.STOCKS["tiers"]`; code: `raking/tier.py`.

### Tier result tracking (16 Dec 2026)
`raking/tiertrack.py` tracks every tiered stock signal with the new method (ITM-2 option, stock SL / 3R, else sell next trading day 15:15): fields `t_*` (`t_result`, `t_opt_exit`, `t_pnl`). Next-day exit uses the live ITM quote (`itm_key`); same-day SL/TP exits are estimated (entry premium + 0.7 x stock move). The Telegram day/week summary shows trades, win % and P&L per tier. Judge the paper test on Strong+Average: win ~40%+, PF > 1.3.

### Index research (16 Dec 2026)
Tested new index setups (previous-day high/low break, gap-and-go, VWAP pullback, 30-min range break) and exits (trails, break-even) on 2022-26 data, then with real option prices (Oct 2024+): none beat the live opening-range break with the wide-range filter (see data/idxnew_research.txt, idxunion_research.txt, idxvix_research.txt). Only change: index alerts get a "low volatility" warning when India VIX < 13 (75 trades, PF 0.8-0.9, negative in both exits). Not blocked. VIX >= 15 as a filter did not hold up.

### Nifty daily-move study (17 Dec 2026)
Avg Nifty day range ~200 pts (median 186), only 37% of days trend (|open-close| >= 60% of range; avg 190 pts) vs ~29 pts net on range days. The first hour is 120 pts, the rest of the day adds ~90. Opening range >= 0.6 x ATR (6% of days): 50% trend days, day range 331 pts; real option prices PF 2.1 (25 trades), 0.43-0.6 PF 1.8 (67). VIX >= 15 days held better after a wide-range break; VIX < 13 worse. Weekday and gap size do not predict trend days. 20-50 pt momentum scalps: break-even in points, negative after option costs (data/nifty_points_research.txt, nifty_daymove_research.txt). Change: index alert marked "Strong" when opening range >= 0.6 x ATR (config `strong_or_width_atr`), label only.

### Stock filter change (18 Dec 2026)
Removed the 20-day volatility cap (`max_rv20` = None): in the real-price one-by-one test the 22 trades it blocked had PF 1.76 (+₹36k) and removing it lifts total to +₹389k vs +₹354k. Kept the prev-day <= 2.7% cap (blocked trades PF 0.94, removing it costs ~₹14k) and the strength-vs-Nifty 1.5% rule (without it PF 1.00).

### Tier check on real-price trades, expiry 10-20 days (19 Dec 2026)
Strong (stop >= 0.85%): 112 trades, win 46%, PF 2.29, +Rs 380k, positive in 2025 and 2026. Average (0.7-0.85%): 116 trades, win 34%, PF 1.06, +Rs 17k = break-even, so labelled "optional, half size". Weak (<0.7%): PF 0.91, loses. Outside 10-20 days to expiry every band loses except 0-6 days (PF 1.15, marginal). All the profit is in Strong; scale size there, not by taking more signals.

## 19 Dec 2026 - swing: wider stock universe (historical comparison; not the current runtime baseline)
The first comparison below uses the pre-change live cohort at that research checkpoint: turnover >= 25 cr, top 30% momentum, RSI2 < 3. Its reported results remain historical and are not reclassified: 452 trades (1.8/wk), avg +2.40%, PF 2.03, test 2025-26 +1.66%.
- Turnover >= 10 cr: 674 trades (2.6/wk), avg +2.08%, PF 1.86, test +1.54%. Test money/yr +42%.
- Turnover >= 5 cr: 821 trades (3.2/wk), avg +2.05%, PF 1.83, test +1.66%. Test money/yr +83%, but 2022 was -1.3% and thin shares fill worse.
- The extra 10-25 cr shares alone: 249 trades, avg +1.57%, PF 1.60, positive 2023-26.
- Do NOT loosen RSI (<5) or momentum (top 50%/all): signals rise but avg/trade and test results fall.
- No Nifty filter: more trades but test +0.9% (weaker in 2025).
Data: data/swinguniv_research.txt (run_swinguniv_research.py).
- Current runtime baseline from 19 Dec 2026: turnover >= 10 cr (`MIN_TURNOVER_CR`), top 30% momentum, Strong = RSI(2)<2; RSI(2)<5 is a separate shadow-only cohort. Shares outside the old 25 cr list carry "mid-liquidity" in the alert. Nifty filter stays off as before.
- 19 Dec 2026: Weak stock-option signals are no longer sent to Telegram (still tracked on the dashboard).
- 19 Dec 2026: swing Weak signals (RSI2 2-3) stopped at the user's request: RSI_MAX 3 -> 2 (only Strong, RSI2 < 2). Wider 10 cr universe stays.

## 19 Dec 2026 - index options per index, real option prices (data/idxper_research.txt, run_idxper_research.py)
Live rule, 183 trades, PF 1.29, +Rs 66k (1 lot). Bank Nifty PF 2.04 (47), Sensex 1.23 (70), Nifty 0.95 (66). BUT Bank Nifty is the weakest index on the underlying (2022-26 avg R +0.08, PF 1.12), so the option result is a small-sample effect: do not trust.
Friday: 36 trades, win 72%, PF 7.3, +Rs 116k; without Friday the rule is about -Rs 49k. Positive 2024, 2025 and 2026, and also the best day on the underlying (235 trades, avg R +0.42, PF 1.68). Tue/Wed/Thu lose on options (PF 0.4-0.7).
CE side PF 1.5-2.0, PE 0.85-1.1. VIX 13-18 best, < 13 and > 18 lose.
Change: Friday index alerts get a non-blocking "Strong · Friday" label. Nothing is blocked (5 weekday cuts on 183 trades = easy to overfit); judge on live paper results.
- 20 Dec 2026: watchdog.py renamed scan_guard.py. A repo-root file named watchdog.py hides the 'watchdog' library that Streamlit imports, so the Streamlit app never loaded. Never name a file after a library (watchdog, json, requests...).
- 20 Dec 2026: dashboard tabs added: Trades (filter + CSV), Journal (auto daily cards + notes kept in the browser only), Reports (day/week/month, drawdown, expectancy, weekday, hour, tier), Playbook (rules). Code: raking/journal.py. docs/trades.csv is rebuilt with the page.
- 20 Dec 2026: journal upgraded: calendar heat map, summary tiles, weekly review notes, collapsible day cards, mood + 3-check discipline score (browser-only storage), export. Note: JS in journal.py must stay a raw string (r""").
- 20 Dec 2026: Trades tab split Taken / Skipped (what-if results for blocked signals), new Filters tab (funnel, sent vs blocked, filter scorecard, notes), Journal shows skipped signals per day, Overview has open positions and system/Telegram card. First scorecard: sent +Rs 32k (48 trades) vs blocked what-if -Rs 105k (150); only 'Stop too tight' cost money (+Rs 5k, 29 signals).

## 21 Dec 2026: reliability fixes (approved by owner on issue #18; strategy logic unchanged)
- `RULES_VERSION` is now `2026-12-21a`, so Monday's paper data starts a clean rules period.
- Telegram delivery is recorded: `sent_tg` on each signal and `result_sent` on each result. A failed send is retried at the next scan (`live.retry_unsent`). `journal.status_of` uses `sent_tg` when it exists and the old 19 Dec rule for earlier signals.
- A corrupt `data/signals.json` now raises `store.StoreCorrupt` (and keeps a `.bad` copy) instead of loading as empty. The Streamlit page still opens.
- Delivery is **at-least-once**, not exactly-once: Telegram has no idempotency key, so if it accepts a message but the reply is lost, one alert can be sent twice. PR #21 recorded delivery and retried failures; the write-ahead outbox described below (PR #30) now marks such cases as pending or unconfirmed and resends them with a Repeat line, so a duplicate is never silent.
- Every new signal stores `rules_version` (`live.py`); older signals have none and show as "before versioning". The dashboard shows a red data-integrity error and stops when the state file is corrupt; the scanner raises `StoreCorrupt`. Bad files are kept as `*.bad-<timestamp>`, a non-object root counts as corrupt.

## 21 Dec 2026: Telegram write-ahead outbox and same-rules scorecard (branch ai/claude/outbox-and-version-scorecard)
- Every alert is marked `pending` and saved BEFORE the send (`live._deliver`), then `sent` (delivered), `failed` (Telegram refused or no credentials) or `unconfirmed` (timeout or network error, may have arrived). Fields: `tg_state` / `sent_tg` for signals, `result_state` / `result_sent` for results.
- Retry (today only, 3 tries each): `pending` (process died mid-send) and `unconfirmed` go out again with a "Repeat" first line, so a possible duplicate is clearly marked; `failed` goes out as a normal message. Duplicates are still possible but never silent. Not exactly-once: Telegram has no idempotency key.
- Filters tab: new table "Sent vs blocked, same rules version": trades, mean R, median R, profit factor in R, the difference (sent minus blocked) with a 95% range from resampling whole trading days, and a sample label (thin under 30 per side, building, evidence at 100+ per side over 30+ days). "before versioning" is labelled mixed rules and never counts as evidence. Proxy rupees were dropped from this table (R is the cleaner measure).
- First result: sent 48 trades +0.36R vs blocked what-if 113 trades +0.01R, difference +0.34R with a range of -0.11 to +0.94R, which includes zero. So the filters are not proven to help, and also not shown to hurt: keep them, do not tune them on this. The older "blocked would have lost ₹105k" figure mixed regimes and overstated the case. Next real test: trades under `2026-12-21a` only.
