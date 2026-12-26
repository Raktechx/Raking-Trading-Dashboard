# Futures strategy research brief (owner-approved scope, 26 Dec 2026)

Owner: Raktechx. Lead: Claude. Researcher: Muse. Verifier: ChatGPT. Paper trading and alerts only; no real orders; no secrets.

## Scope
- Universe: Nifty, Bank Nifty, Sensex futures plus F&O stock futures.
- Direction: long and short.
- Holding: swing, a few days (test 2, 3, 5 and 10 trading days).
- Sizing for paper results: 1 lot per trade.

## Rules for honest results
- Judge on NET profit after brokerage, STT/CTT, exchange and stamp charges, and slippage. Use futures cost formulas, not option costs.
- Use only data available before each entry. No lookahead. Next-day-open or next-bar fills.
- Roll to the next expiry in the last days of the contract; model the roll cost.
- Walk-forward: train on earlier years, test on later years, and report both.
- Report trade count, win rate, average R, profit factor, max drawdown, and a bootstrap 95% range of net profit.
- Margin: report approximate margin per lot and return on margin.
- Short side: report separately from long side.

## Deliverable
A research PR with scripts, a results table, and a short plain-language verdict: promote, shadow-test, or drop. No dashboard or scan changes until Claude approves.

## Promotion gate (same as other strategies)
At least 20 priced paper closes in shadow, positive net lower bound, and stable over several sessions.
