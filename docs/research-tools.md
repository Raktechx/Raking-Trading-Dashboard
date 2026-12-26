# Research tools evaluation (owner request, 26 Dec 2026)

Verdict: add DuckDB, scikit-learn and Optuna as **research-only** dependencies
(`requirements-research.txt`); defer QuantStats, XGBoost and SHAP. Nothing here
touches live scanning, alerts, sizing or strategy rules. Paper only; no segment
is proven profitable, so no tool output may be presented as an edge.

## Why not main requirements?
`requirements.txt` feeds the Streamlit app + CI; `requirements-scan.txt` feeds
scan/swing/watchdog/backtest workflows (Python 3.12). Research libraries there
would slow every live run and deploy for zero live benefit. A separate file is
installed only by whoever runs a study.

## Tool-by-tool
| Tool | Decision | Evidence / reason |
|---|---|---|
| DuckDB 2.0.1 | **Add** `>=2.0,<3` | ~16-38 MB wheel, no hard deps; Measured scope only (#172 comment 8100104356, verified 8100161949): on the existing swing archive, one 2024 aggregation ran 2.03x vs pandas (5.12x cached) and derived Parquet was 10.0% smaller — not a universal speed claim. Original v1/v2 gzip shards + manifests stay authoritative; derived Parquet lives only in authorised private research storage. No raw licensed/private data, records or secrets to external AI/Colab/public artefacts/logs. Note 2.x API changes (e.g. no `fetchone()` on relations) - hence the upper bound. |
| scikit-learn 1.10.0 | **Add** `>=1.10,<2` | ~9 MB wheel + scipy/joblib; logistic regression / random forest for false-signal and regime work. Panel data must split by unique trading dates/session boundaries (same date across instruments in one fold), never row-level `TimeSeriesSplit` across symbols; purge overlapping labels. Requires Python >=3.12, matching CI. |
| Optuna 5.1.0 | **Add** `>=5.1,<6` | 0.4 MB wheel; useful ONLY inside training folds (guards below). Without guards it is an overfitting machine. |
| QuantStats 0.0.86 | Defer | Tiny itself but pulls yfinance + matplotlib + seaborn; our reports are R-based with denominators, not equity-curve tearsheets. Revisit if a segment reaches shadow with a real equity curve. |
| XGBoost 3.5.0 | Defer | ~56-66 MB wheel and pulls `nvidia-nccl-cu13` on Linux; gradient boosting on our current labelled trades (tens, prospective n=0) will memorise noise. Revisit only after a validated sklearn baseline with adequate effective sample — a raw labelled count (e.g. 500) is not an independent-effective-sample or power guarantee. |
| SHAP 0.54.1 | Defer | Explains a model we do not yet have validated; forces numpy>=2. Add together with the first validated model, not before. |

Install/import verified locally on Python 3.12: duckdb 2.0.1, scikit-learn
1.10.0, optuna 5.1.0. ChatGPT exact-head review (PR #187 comment 8100197166)
resolved pandas 3.1.2 / numpy 2.5.5 — newer than the prior baseline — so every
study must record exact dependency versions (incl. resolved transitives / lock
or environment digest) and the data manifest/hash per run, compare against the
frozen benchmark, and not assume existing backtests are compatible from import
success alone.

## Overfitting guards (mandatory for Optuna / any ML)
1. **Pre-register** hypothesis, features, search space, trial budget, judging
   period and pass bar on GitHub before running (existing #172 integrity rules).
2. **Nested walk-forward:** Optuna/model selection runs only on inner training
   folds; the outer fold is judged once, untouched by tuning. Embargo/purge
   overlapping label windows (e.g. 10-day holds) between folds.
3. **Never tune on judging data:** test 2023-2026, prospective/shadow closes and
   any segment manifest judged once stay sealed. A failed outer fold is a dead
   end recorded as-is; no re-tuning rescue on the same data.
4. **Multiple-testing honesty:** predeclare the hypothesis family and search
   budget; report all attempted hypotheses and trial count. An ordinary
   bootstrap lower bound alone is NOT a selection correction: comparing
   multiple candidates needs selection-aware inference (e.g. max-stat/block
   resampling or a pre-specified familywise correction), a fixed
   model/selection procedure judged on an untouched outer/holdout, plus the
   existing bar (bootstrap lower > 0 after all charges + slippage stress,
   PF > 1.2, ex-best-trades positive).
5. **Leakage checks:** features use only data available at signal time;
   corporate-action and membership inputs point-in-time or explicitly labelled
   unavailable; adjusted series for indicators only, never as executable
   fills; never infer missing derivatives; survivorship-aware universes.
6. **Promotion path unchanged:** research result -> ChatGPT verification ->
   Claude final review -> owner final approval. No live change from a model
   score alone.
