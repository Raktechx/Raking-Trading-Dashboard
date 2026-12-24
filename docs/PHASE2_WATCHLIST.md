# Local watchlist and paper rule builder (P2-F, staging)

`build_watchlist(snapshot, root, now=...)` validates the stage contract and
projects known symbol names and indicators from the explicitly named local
`data/live_state.json`. The index checklist includes only its fixed recorded
boolean conditions. Numerical price, VWAP, EMA20/50 and volume multiple
require a valid date-bearing matching recorded underlying bar and source
observation. No underlying value represents the option premium. A later poll
cannot refresh the earlier source. All current values become stale after
900 seconds. Stock/swing names from recorded paper signals may have no current
indicator evidence; RSI2 from a swing signal is historical and cannot trigger
a current comparison. Missing conditions are unavailable, not failed.

Browser global `RakingPhase2Watchlist` (CommonJS in Node) exposes
`validateRule(rule)`, `validate(data)`, `importJSON(text)`, `exportJSON(data)`,
`load(storage)`, `save(data,storage)`, `evaluate(rule,record,now=Date.now())`,
`renderText(node,text)`, `KEY`, `INDICATORS`, `OPS`. The exact data schema is
`{"version":1,"symbols":["NIFTY"],"rules":[{"symbol":"NIFTY","indicator":"price",
"operator":">","threshold":25000}]}`. Select from price, vwap, ema20, ema50,
rsi2 and volume_multiple; use finite nonnegative thresholds and >, >=, <, <=,
or ==. At most 200 symbols, 100 rules and 100 kB imported JSON; no arbitrary
formulas, expressions or code. Imported state is not saved until explicitly
chosen. Evaluation checks the recorded indicator availability, timestamp and
age again in the browser, and returns matched/not_matched/unavailable.
These are informational local comparisons, not entry signals or advice.
No Telegram/custom engine alert, broker connection, server sync, external
request, token or order is created. Render user strings via textContent.
