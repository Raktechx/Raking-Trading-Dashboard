from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from raking.index_quiet_study import HOURS, aggregate, analyze, write_reports


def data(n=17):
    rows = []
    for j in range(n):
        day = date(2026, 11, 1) + timedelta(days=j)
        for i, hm in enumerate(HOURS):
            # Daily TR=10, prior-day close 100. Current OR width 4.3.
            hi, lo, close = (102.3, 98, 100) if i < 3 else (105, 95, 100)
            if i == 3:
                close = 104
            rows.append({"ts": f"{day} {hm}", "name": "NIFTY", "open": 100,
                         "high": hi, "low": lo, "close": close})
    return pd.DataFrame(rows)


def first(rows, day=date(2026, 11, 16)):
    return next(r for r in rows if r["day"] == day and r["window"] == "OR15")


def test_prior_atr_and_no_future_bars():
    source = data()
    before = first(analyze(source))
    assert before["atr"] == 10
    assert abs(before["ratio"] - 0.43) < 1e-9
    assert before["price_break"]
    assert before["ema_break"]
    gate = next(c for c in aggregate([before]) if c["split"] == "train" and c["index"] == "NIFTY" and c["window"] == "OR15" and c["threshold"] == 0.43)
    assert gate["passing_width"] == 1 and gate["below_threshold"] == 0
    # Alter later same-day afternoon and later days; morning diagnostics unchanged.
    later = source.ts > "2026-11-16 10:00"
    changed = source.copy()
    changed.loc[later, "high"] = 1000
    after = first(analyze(changed))
    assert after == before


def test_missing_duplicate_and_empty_holdout():
    source = data()
    missing = source.loc[source.ts != "2026-11-02 15:25"]
    assert first(analyze(missing))["atr"] is None
    duplicate = pd.concat([source, source.loc[source.ts == "2026-11-16 09:20"]], ignore_index=True)
    row = first(analyze(duplicate))
    assert row["ratio"] is None and row["price_break"] is None
    cells = aggregate(analyze(source))
    holdout = [c for c in cells if c["split"] == "heldout"]
    assert all(c["observed"] == 0 and c["below_threshold"] is None and c["price_break_days"] is None for c in holdout)


def test_real_archive(tmp_path):
    root = Path(__file__).resolve().parents[1]
    cells = write_reports(root / "data/idxbars_research.csv.gz", tmp_path)
    baseline = [c for c in cells if c["split"] == "train" and c["window"] == "OR15" and c["threshold"] == 0.43]
    assert [c["observed"] for c in baseline] == [14, 14, 14]
    assert [c["or_atr_known"] for c in baseline] == [3, 3, 3]
    assert [c["below_threshold"] for c in baseline] == [2, 2, 2]
    assert [c["price_break_days"] for c in baseline] == [12, 10, 11]
    assert [c["ema_break_days"] for c in baseline] == [8, 8, 7]
    assert all(c["observed"] == 0 for c in cells if c["split"] == "heldout")
    assert (tmp_path / "index-quiet-days.md").read_bytes() == (root / "docs/research/index-quiet-days.md").read_bytes()
    assert (tmp_path / "index-quiet-days.csv").read_bytes() == (root / "docs/research/index-quiet-days.csv").read_bytes()


def test_width_is_not_promoted_by_display_rounding():
    row = {"name": "NIFTY", "split": "train", "window": "OR15", "day": date(2026, 11, 16),
           "complete_session": True, "ratio": 0.429, "price_break": True, "ema_break": True}
    cell = next(c for c in aggregate([row]) if c["split"] == "train" and c["index"] == "NIFTY"
                and c["window"] == "OR15" and c["threshold"] == 0.43)
    assert cell["below_threshold"] == 1 and cell["passing_width"] == 0
