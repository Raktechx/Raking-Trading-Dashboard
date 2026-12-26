# Research tools evaluation (owner request, 26 Dec 2026)

Verdict: add DuckDB, scikit-learn and QuantStats as **research-only**
dependencies (`requirements-research.txt`); defer Optuna, XGBoost and SHAP to
guarded-later. Nothing here
touches live scanning, alerts, sizing or strategy rules. Paper only; no segment
is proven profitable, so no tool output may be presented as an edge.

Owner order 26 Dec 23:55 IST: DuckDB, scikit-learn, QuantStats first;
XGBoost/SHAP/Optuna guarded later. This amendment follows that order exactly
(QuantStats in, Optuna out until its guard conditions are met), superseding
the first version of this PR. ChatGPT to re-verify the new exact head;
Claude final review; owner final approval.

## Why not main requirements?
`requirements.txt` feeds the Streamlit app + CI; `requirements-scan.txt` feeds
scan/swing/watchdog/backtest workflows (Python 3.12). Research libraries there
would slow every live run and deploy for zero live benefit. A separate file is
installed only by whoever runs a study.

## Tool-by-tool
| Tool | Decision | Evidence / reason |
|---|---|---|
| DuckDB 2.0.1 | **Add** `>=2.0,<3` | ~16-38 MB wheel, no hard deps. Measured scoped benchmark only (#172, ChatGPT 8100104356, Muse-verified 8100161949): on the existing swing archive (1,532,021 rows) one 2024 aggregation matched counts exactly and ran ~2.03x vs pandas cold / ~5.12x cached — one aggregation, not a universal speed claim. Original v1/v2 gzip shards + manifests stay authoritative; derived Parquet is a cache only, kept in authorised private research storage. Note 2.x API changes (e.g. no `fetchone()` on relations) - hence the upper bound. |
| scikit-learn 1.10.0 | **Add** `>=1.10,<2` | ~9 MB wheel + scipy/joblib; logistic regression / random forest for false-signal and regime work. Requires Python >=3.12, matching CI. Panel splits must be by unique trading dates (guard 2), not row-level `TimeSeriesSplit` across symbols. |
| QuantStats 0.0.86 | **Add** `>=0.0.86,<0.1` | Research-only profitability/risk statistics, adapted to R-based series: feed it a dated daily R (or % return) series from our own records and use `stats` functions (drawdown, win rate, Sharpe) as descriptive reporting only, always beside n, denominators, PF, expectancy and the bootstrap bar. Caveats: its Sharpe/Sortino annualise assuming daily returns, so label the basis and never compare annualised figures across different trade frequencies; tearsheet equity-curve assumptions do not fit capped/pre-cost R. It pulls yfinance + matplotlib + seaborn as dependencies — yfinance fetching must never be used as a data source (manifest data only, #172). Install/import verified 27 Dec 2026 on Python 3.12 (quantstats 0.0.86, pandas 3.1.2, numpy 2.5.5, scipy 1.18.1, matplotlib 3.11.2, seaborn 0.13.2, yfinance 1.9.0); a 5-point toy R series returned Sharpe/max-drawdown/win-rate as expected. Toy check is plumbing only, not a profitability result. |
| Optuna 5.1.0 | Defer, guarded later | 0.4 MB wheel, but useful ONLY inside training folds (guards below); without guards it is an overfitting machine. Add only after a validated scikit-learn baseline exists and a study pre-registers its search space/budget. |
| XGBoost 3.5.0 | Defer | ~56-66 MB wheel and pulls `nvidia-nccl-cu13` on Linux; gradient boosting on our current labelled trades (tens, prospective n=0) will memorise noise. A labelled count alone (e.g. 500) is not an effective-sample or power guarantee; revisit only with a validated scikit-learn baseline and a pre-registered power/effective-sample check. |
| SHAP 0.54.1 | Defer | Explains a model we do not yet have validated; forces numpy>=2. Add together with the first validated model, not before. |

Install/import verified locally on Python 3.12: duckdb 2.0.1, scikit-learn
1.10.0 (first version of this PR; ChatGPT independently verified that fresh
isolated install, pip check clean, pandas 3.1.2 / numpy 2.5.5 resolved, and
asked for the guard clarifications now in this document), quantstats 0.0.86
(this amendment, versions above). ChatGPT re-verification of the amended
exact head is still due — the earlier verification does not carry over. The loose ranges can
resolve newer pandas/numpy than the prior baseline, so import success does
not establish compatibility of all existing backtests: every study records
exact resolved dependency versions (lock file or environment digest) plus the
data manifest/hash it ran on, and compares against the frozen benchmark
before trusting numbers.

Data handling: no raw licensed data, private records or secrets to external
AI services, Colab, public artifacts or logs. Derived caches live only in
authorised private research storage; gzip shards/manifests remain the source
of truth.

## Overfitting guards (mandatory for Optuna / any ML)
1. **Pre-register** hypothesis family, features, search space, trial/search
   budget, judging period and pass bar on GitHub before running (existing
   #172 integrity rules). Report all attempted hypotheses, not only winners.
2. **Nested walk-forward, panel-correct:** Optuna/model selection runs only
   on inner training folds; the outer fold is judged once, untouched by
   tuning. Split by unique trading dates/session boundaries — the same date
   across all instruments stays in one fold; never row-level splits across
   symbols. Embargo/purge overlapping label windows (e.g. 10-day holds)
   between folds.
3. **Never tune on judging data:** test 2023-2026, prospective/shadow closes and
   any segment manifest judged once stay sealed. A failed outer fold is a dead
   end recorded as-is; no re-tuning rescue on the same data.
4. **Multiple-testing honesty:** an ordinary bootstrap lower bound alone is
   not a selection correction. Evaluate a fixed model/selection procedure on
   an untouched outer/holdout set; when comparing multiple candidates use
   appropriately corrected inference (selection-aware max-stat/block
   resampling or a pre-specified familywise correction), plus the existing
   bar: after all charges and slippage stress, expectancy > 0, PF > 1.2,
   ex-best-trades positive. Report trial count and uncertainty.
5. **Leakage checks:** features use only data available at signal time;
   corporate-action and membership inputs point-in-time or explicitly
   labelled unavailable; adjusted series for indicators only, as-traded
   prices for executable fills; never infer missing derivatives;
   survivorship-aware universes.
6. **Promotion path unchanged:** research result -> ChatGPT verification ->
   Claude final review -> owner final approval. No live change from a model
   score alone.
