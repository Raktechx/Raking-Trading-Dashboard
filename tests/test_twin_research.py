from run_twin_research import day_block_ci, fmt_pf, metrics, net_pnl, stt_pct

S = {"day": "2026-05-01", "opt_entry": 100.0, "opt_exit": 110.0,
     "lot_size": 50, "risk_pts": 10.0, "opt_sl": 90.0, "result": "TP"}


def test_stt_step():
    assert stt_pct("2026-03-31", True) == 0.10
    assert stt_pct("2026-04-01", True) == 0.15
    assert stt_pct("2026-05-01", False) == 0.10


def test_slippage_and_entry_worsen_reduce_pnl():
    base = net_pnl(S, 0.0, 0.0, True)
    assert net_pnl(S, 1.0, 0.0, True) < base
    assert net_pnl(S, 0.0, 2.0, True) < base
    assert net_pnl(S, 0.0, 0.0, False) > base  # uncorrected STT flatters


def test_metrics_and_ci():
    rows = [S, {**S, "day": "2026-05-02"}]
    m = metrics(rows, [100.0, -50.0])
    assert m["n"] == 2 and m["pf"] == 2.0 and m["dd"] == -50.0
    assert abs(m["avg_r"] - 0.05) < 1e-9  # premium R: (100-90)*50
    lo, hi = day_block_ci(rows, [100.0, -50.0], reps=200)
    assert lo <= 25.0 <= hi


def test_empty_cohort_pf_is_none():
    m = metrics([], [])
    assert m["n"] == 0 and m["pf"] is None
    assert fmt_pf(m["pf"]) == "n/a"
    assert fmt_pf(float("inf")) == "inf"
