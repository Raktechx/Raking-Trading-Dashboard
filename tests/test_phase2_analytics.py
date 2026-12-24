from datetime import datetime, timezone, timedelta
from pathlib import Path

from raking.phase2_analytics import build_analytics
from raking.staging_snapshot import build_staging_snapshot

NOW = datetime(2026, 12, 24, 14, tzinfo=timezone.utc)


def _model(n=24, *, blocked=False, same_day=False, unknown_strategy=False):
    rows = {}
    for i in range(n):
        day = (NOW.date() - timedelta(days=1 if same_day else 1 + i % 4)).isoformat()
        ident = f"s{i}"
        rows[ident] = {"id": ident, "index": "NIFTY", "group": "INDEX", "day": day,
                       "side": "CE", "signal_time": f"09:{i % 20 + 30:02}", "exit_time": "11:00",
                       "result": "TP" if i // 4 % 2 else "SL", "expiry": "2026-12-31",
                       "opt_entry": 100, "opt_exit": 120 if i // 4 % 2 else 90, "opt_sl": 90,
                       "lot_size": 65, "score": 75, "grade": "A", "blocked": blocked,
                       "strategy_id": None if unknown_strategy else "recorded"}
    return build_staging_snapshot(rows, generated_at=NOW)


def test_complete_net_and_ci_reuse_ledger(tmp_path: Path):
    snap = _model()
    a = build_analytics(snap, tmp_path, now=NOW)
    row = a["cohorts"][0]
    assert row["n"] == 24 and row["days"] == 4 and row["sample_status"] == "complete_modeled_paper"
    assert row["net_pnl"] == snap["reconciliation"][0]["net_pnl"]
    assert row["ci_low"] <= row["expectancy_r"] <= row["ci_high"]
    assert row["max_win_streak"] is None  # simultaneous mixed signs: no invented order
    assert row["equity_curve"] and row["rolling_expectancy"]
    assert sum(x["count"] for x in row["net_r_distribution"]) == 24
    cost = row["cost_drag"]
    assert abs(cost["net_inr"] - (cost["gross_inr"] - cost["fees_inr"] - cost["slippage_inr"])) < 1e-7


def test_missing_dimension_does_not_claim_performance(tmp_path):
    result = build_analytics(_model(unknown_strategy=True), tmp_path, now=NOW)
    for dim in ("regime", "strategy"):
        row = result["dimensions"][dim][0]
        assert row["n"] == 24 and row["dimension_value"] is None
        assert row["net_pnl"] is row["ci_low"] is None
        assert row["sample_reason"] == "dimension_evidence_missing"
    assert result["cohorts"][0]["net_pnl"] is not None


def test_thin_and_single_day_suppress_metrics(tmp_path):
    for snap in (_model(19), _model(24, same_day=True)):
        row = build_analytics(snap, tmp_path, now=NOW)["cohorts"][0]
        assert row["sample_status"] == "insufficient_data"
        assert row["net_pnl"] is row["ci_low"] is row["equity_curve"] is None


def test_no_prospective_source_no_shadow_claim(tmp_path):
    result = build_analytics(_model(blocked=True), tmp_path, now=NOW)
    assert result["cohorts"][0]["cohort"] == "blocked-counterfactual"
    shadow = result["shadow_comparison"][-1]
    assert shadow["kind"] == "shadow" and shadow["sample_status"] == "unavailable"
    assert shadow["n"] is shadow["net_pnl"] is None and shadow["promotion"] == "never"


def test_empty_is_not_zero_performance(tmp_path):
    snap = build_staging_snapshot({}, generated_at=NOW)
    out = build_analytics(snap, tmp_path, now=NOW)
    assert out["status"] == "unavailable" and not out["cohorts"]
