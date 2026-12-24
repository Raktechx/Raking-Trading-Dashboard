# Phase 2 shadow-only engine research (P2-J)

All output is descriptive historical research or a prospective gate status;
none is a signal, an alert, an order, or a live strategy/rule change.
`build_shadow_studies(snapshot, root, now=timezone-aware-time)` reads only
named recorded source artifacts. No network or production dispatch.

## Data dictionary

* `mode`: `shadow_only_no_promotion`. `train_start`/ `train_end` /
  `heldout_start`: frozen ISO date boundaries 16 Nov–10 Dec / 11 Dec onward.
  `snapshot_source_observed_at`: supplied validated staging source timestamp,
  which is not the research archive's observation timestamp.
* `regime_daily[]`: `symbol` fixed index names, `day` ISO IST session day,
  `split` train/heldout, `source` fixed text, `prior_as_of` last observed
  session date or null, `prior_complete_count` number of complete prior sessions
  in 15-row window, `unobserved_weekdays` missing weekdays (including possible
  holidays) between these observed dates and session, `calendar_coverage`
  observed_sessions_only, `session_complete` complete 75 five-minute spot
  bars. ATR14/ATR5 are prior-session spot-price points, volatility_ratio
  dimensionless, displacement_atr signed dimensionless; null when evidence
  incomplete. Fixed classifier uses high volatility ATR5/ATR14 >=1.5, else
  five-session close displacement >=2 or <=-2 ATR14 as trend up/down,
  else range. No thresholds fitted to outcomes. Current session results are
  never used in its label. Prior 15 **observed** complete sessions are required;
  no assumed holiday classification, no imputed bars, no missing-day labels.
* `option_cells[]`: frozen `split`, recorded `cohort` (unblocked/blocked
  counterfactual/unknown), `group` STOCK/INDEX, `dimension` fixed subgroup,
  `bucket` label including missing exposure, `slippage_pct_per_side`
  0/0.5/1%, `records` all included records, `closed` same-session outcomes,
  `priced_closed` valid priced outcomes, `days` distinct priced days,
  `net_inr` aggregate modeled paper INR after dated option fees and adverse
  slippage (null if no valid priced outcomes), `net_r_mean` and `ci_low` /
  `ci_high` day-block 95% bootstrap limits dimensionless; withheld for
  <20 priced closes, fewer than two days or unknown exposure. `evidence`
  coverage/sample status, `decision` research_only_no_promotion. Stock
  subgroup thresholds predeclared volume multiple 1.5, ATM OI change 5%,
  signal-time premium spread 2% of midquote; spread uses only explicitly
  recorded opt_bid_at_signal/opt_ask_at_signal. Index expiry is dated
  contract day vs trading day, not a guessed weekday; no unselected attempts.
  Blocked counterfactuals remain separate; no actual fills or promotion.
* `swing_exit_cells[]`: fixed variant, split, source_as_of, slippage percentage
  per side, closed count, legacy_fee_proxy_inr, verified_net_inr (null),
  evidence and research_only_no_promotion decision. Existing archive-based
  baseline, trend, liquidity and hold-5 studies retained. Unverified equity
  tariff prevents net claims; legacy proxy is clearly distinct.
* `sources`: SHA-256 per named source or null; digests provide provenance,
  not authenticity. `prospective`: observed_sessions/priced_closed null
  until an approved public observation location exists, minimum 10 sessions
  and 20 priced closes, positive 95% day-block lower bound at every slippage,
  never automatic promotion. `limitations`: fixed explanatory text.

## Weekly research and prospective follow-up

The existing unmodified offline weekly action regenerates its Phase-1 option
and swing reports and appends the new tables to weekly.md, using the swing
aggregate generated in that same invocation. No new schedule or provider/
Telegram API is created. No scanner or strategy files change. See the Phase-1
[prospective protocol](research/shadow-protocol.md) to register an exact
variant and ingest actual same-day source reports only; a prospective
producer/approved source locator remains absent. No missing session can
be counted as zero trades or a successful day. Keep variant decisions
shadow-only until independently verified real evidence and Claude approval.
