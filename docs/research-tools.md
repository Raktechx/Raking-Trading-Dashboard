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
| DuckDB 2.0.1 | **Add** `>=2.0,<3` | ~16-38 MB wheel, no hard deps; SQL over Parquet/CSV shards from the private download will beat pandas scans as segments complete. Note 2.x API changes (e.g. no `fetchone()` on relations) - hence the upper bound. |
| scikit-learn 1.10.0 | **Add** `>=1.10,<2` | ~9 MB wheel + scipy/joblib; logistic regression / random forest for false-signal and regime work with `TimeSeriesSplit`. Requires Python >=3.12, matching CI. |
| Optuna 5.1.0 | **Add** `>=5.1,<6` | 0.4 MB wheel; useful ONLY inside training folds (guards below). Without guards it is an overfitting machine. |
| QuantStats 0.0.86 | Defer | Tiny itself but pulls yfinance + matplotlib + seaborn; our reports are R-based with denominators, not equity-curve tearsheets. Revisit if a segment reaches shadow with a real equity curve. |
| XGBoost 3.5.0 | Defer | ~56-66 MB wheel and pulls `nvidia-nccl-cu13` on Linux; gradient boosting on our current labelled trades (tens, prospective n=0) will memorise noise. Revisit at >=500 labelled closed trades per segment. |
| SHAP 0.54.1 | Defer | Explains a model we do not yet have validated; forces numpy>=2. Add together with the first validated model, not before. |

Install/import verified locally on Python 3.12: duckdb 2.0.1, scikit-learn
1.10.0, optuna 5.1.0 with pandas/numpy from the scan requirements.

## Overfitting guards (mandatory for Optuna / any ML)
1. **Pre-register** hypothesis, features, search space, trial budget, judging
   period and pass bar on GitHub before running (existing #172 integrity rules).
2. **Nested walk-forward:** Optuna/model selection runs only on inner training
   folds; the outer fold is judged once, untouched by tuning. Embargo/purge
   overlapping label windows (e.g. 10-day holds) between folds.
3. **Never tune on judging data:** test 2023-2026, prospective/shadow closes and
   any segment manifest judged once stay sealed. A failed outer fold is a dead
   end recorded as-is; no re-tuning rescue on the same data.
4. **Multiple-testing honesty:** report trial count; a best-of-N Optuna result
   needs deflated significance / bootstrap lower bound > 0 after all charges
   and slippage stress, PF > 1.2, ex-best-trades positive (existing bar).
5. **Leakage checks:** features use only data available at signal time;
   corporate-action-adjusted series for indicators, as-traded prices for fills;
   survivorship-aware universes.
6. **Promotion path unchanged:** research result -> ChatGPT verification ->
   Claude final review -> owner final approval. No live change from a model
   score alone.
