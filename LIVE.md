# 📈 Raking the Trader — Live

**Last update:** 15 Dec 2026, 15:45:20 IST · ⚪ Market closed

## Today's signals

No signal yet today.

## Paper trading record

Signals 48 · closed 48 · win rate 50.0% · total 17.16 R · max drawdown -2.94 R · since 2026-11-16

_Updated about every 5 minutes during market hours. Full page: `docs/index.html`._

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
