# Raking the Trader · Paper dashboard preview

This updates the Streamlit staging page only. Keep the existing paired snapshots under docs/next and the public research CSVs under docs/research.

- Run `python -m raking.desk_preview` to generate Raking-Preview.html in the current directory. Open it in a browser with JavaScript enabled.
- Run `streamlit run app.py` to serve the same interface locally at `/next`.
- Run `python -m pytest -q tests/test_desk_preview.py tests/test_next_static.py tests/test_next_streamlit.py` to check presentation and validation.

The preview reads the paired snapshot on generation. It has no live feed. Source details show the observation time. The time beside market status refers to that snapshot. Session counts use its IST date. Blocked signals stay separate from open paper positions. Tap a segment to filter the paper ledger by segment and unblocked cohort. The ledger filters stay in place until changed or the page reloads. The stock options chart uses the existing cumulative series ordered by close, with equally spaced points. Tap or use arrow keys to inspect values. One close timestamp can include multiple trades.

The original overview used broader totals. This preview labels each segment separately. Missing costs prevent a reliable combined figure. Paper results are simulated. No strategy, order, alert, workflow, routing or deployment changes are included. Revert the presentation commit to restore the former staging route. No live routing files are modified.
