# WP-C6 swing shadow study

- Committed daily archive as of **2026-12-18**; 1 malformed/conflicting rows excluded.
- Fixed train 2026-11-16–2026-12-10; independent held-out 2026-12-11–2026-12-18.
- No future bar may cross a split boundary; pending/open/unknown trades are censored, not assumed closed.
- No point-in-time constituent history: archive selected current-listed shares on full-history average turnover; survivorship and selection bias remain. Historical scores are descriptive only.
- Frozen wide baseline: 10 cr trailing 20-day turnover, price ≥ ₹50, positive signal-day volume, current-universe maturity proxy ≥221 bars and ≥10 cr rolling up to 260 sessions, above SMA200, top 30% 126-session momentum, RSI2 < 2, ATR% ≤8. All indicators use signal-date information only.
- Fixed shadows (no alert or live code): trend above SMA50 with SMA50>SMA200, turnover ≥25 cr, or 5-day time exit; one pending/open per symbol and no capital cap. Entry limit 2% below close next session, 6 ATR stop, 2 ATR target, baseline time exit 10 observed sessions after entry. Gap through entry and stop remains unverified; same-day stop wins, no same-day target assumption.
- Daily candles do not verify actual intraday execution or spread; missing/zero-volume entry or exit bars are unresolved; no forward fill.
- 10 shares; slippage 0/0.5/1% **per side**, adverse both directions. Existing swing COST=0.003 is only a hypothetical 0.15% per-side turnover deduction. raking.costs supports options/futures, not dated equity delivery charges; verified net P&L, net PF/win/drawdown are unavailable. No option-leg prices studied.
- Proxy R uses initial observed entry minus frozen stop; count, unresolved and not-filled are separate. Rate/PF/CI/drawdown withheld below 20 closed; CI resamples 2,000 whole signal-day blocks, not independent trade rows. Day clusters still share overlapping holdings. Drawdown is realized exit-day rupees, not mark-to-market.

## Baseline slippage 0% and variants (legacy cost proxy only)

| Split | Variant | Eligible | Busy | Attempts | Closed | Not filled | Unresolved | Gross ₹ | Legacy proxy ₹ | Proxy mean R / 95% CI |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| train | shadow_baseline_wide | 48 | 11 | 37 | 10 | 24 | 3 | 4,459.90 | 4,269.88 | insufficient data |
| train | shadow_trend50 | 48 | 11 | 37 | 10 | 24 | 3 | 4,459.90 | 4,269.88 | insufficient data |
| train | shadow_liquidity25 | 29 | 7 | 22 | 6 | 15 | 1 | 1,833.80 | 1,742.40 | insufficient data |
| train | shadow_hold5 | 48 | 11 | 37 | 11 | 24 | 2 | 3,771.20 | 3,557.32 | insufficient data |
| holdout | shadow_baseline_wide | 7 | 0 | 7 | 0 | 6 | 1 | N/A | N/A | insufficient data |
| holdout | shadow_trend50 | 7 | 0 | 7 | 0 | 6 | 1 | N/A | N/A | insufficient data |
| holdout | shadow_liquidity25 | 4 | 0 | 4 | 0 | 3 | 1 | N/A | N/A | insufficient data |
| holdout | shadow_hold5 | 7 | 0 | 7 | 0 | 6 | 1 | N/A | N/A | insufficient data |

Full slippage sensitivities and coverage: [master-swing.csv](master-swing.csv).

## Separate stored-record audit

- Stored state: 1 pending, 5 open, 7 closed records as of 2026-12-23.
- These observed records are a separate paper-record audit, not added to the simulated archive cohort.
- Event archive 2026-12-03–2026-12-23: 29 SIGNAL, 12 BOUGHT, 15 NOT FILLED. Logs are not exhaustive before their start date.
- Record/event logs do not store daily pre-entry turnover, SMA50/200 or complete price paths. They cannot independently establish trend/hold counterfactuals. The 19 Dec universe widening is later than the daily archive endpoint; this is a retrospective fixed-rule shadow, not a reconstruction of then-live settings.

## Decision

**Shadow only.** Missing complete held-out follow-up, a point-in-time universe, executable fill evidence and verified dated equity costs preclude promotion. Preserve the widened universe and the existing Strong-only RSI2<2 Telegram rule. No strategy changes are proposed or applied.
