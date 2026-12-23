import run_muse_next_research as m


def row(**kw):
    base = {"id": 1, "created_at": "2026-12-24T10:00:00+05:30",
            "group": "STOCK", "index": "RELIANCE", "day": "2026-12-24",
            "signal_time": "10:00", "strike": 100, "side": "CE",
            "opt_entry": 10, "alt_result": "TP", "alt_exit_premium": 20,
            "alt_exit_time": "11:00", "alt_risk_premium": 5,
            "expiry": "2026-12-31", "lot_size": 25, "grade": "A", "score": 82}
    base.update(kw)
    return base


def test_tracker_counts_only_prospective_closed_complete():
    rows = [row(), row(id=2, created_at="2026-12-20T10:00:00+05:30"),
            row(id=3, alt_result="OPEN"), row(id=4, alt_exit_premium=None),
            row(id=5, grade="B", score=70)]
    cells = m.cell_counts(rows)
    assert cells["A>=80"] == 1 and cells["B>=70"] == 1
    assert cells["B>=75"] == 0
    assert "prospective_closed_total=2" in m.tracker_line(rows, "2026-12-24")


def test_append_tracker_idempotent_per_date(tmp_path):
    p = tmp_path / "t.txt"
    m.append_tracker([row()], p, "2026-12-24")
    m.append_tracker([row(), row(id=2)], p, "2026-12-24")
    lines = p.read_text().splitlines()
    assert len(lines) == 1 and "prospective_closed_total=2" in lines[0]


def test_index_zero_signal_days():
    rows = [row(day="2026-12-21"),
            row(id=2, group="INDEX", index="NIFTY", day="2026-12-22",
                vwap=100, entry=101)]
    z = m.index_zero_signal(rows)
    assert z["zero_days"] == ["2026-12-21"]
    assert z["per_index"]["NIFTY"]["zero_days"] == 1
    assert z["ema_fields_anywhere"] == []


def test_swing_sensitivity_keeps_baseline_and_worsens():
    swing = {"closed": [
        {"entry": 100, "exit": 110, "ret": 0.10, "rsi2": 0,
         "entry_date": "2026-12-01"},
        {"entry": 100, "exit": 90, "ret": -0.10, "rsi2": 3.0,
         "entry_date": "2026-12-02",
         "opt": {"symbol": "X"}}]}
    s = m.swing_sensitivity(swing)
    assert abs(s["all"][0.0]["mean"] - (-0.003)) < 1e-9
    assert s["all"][1.0]["mean"] < s["all"][0.5]["mean"] < s["all"][0.0]["mean"]
    assert s["rsi2_lt2_turnover_unverified"][0.0]["n"] == 1  # RSI2=0 kept
    assert s["shadow_rsi2_2_to_lt5"][0.0]["n"] == 1
    assert s["overlay_records"] == 1


def test_swing_sensitivity_missing_rsi2_and_ci_unavailable():
    swing = {"closed": [
        {"entry": 100, "exit": 110, "ret": 0.10,
         "entry_date": "2026-12-01"},
        {"entry": 100, "exit": 90, "ret": -0.10, "rsi2": None,
         "entry_date": "2026-12-01"}]}
    s = m.swing_sensitivity(swing)
    assert s["rsi2_lt2_turnover_unverified"][0.0]["n"] == 0
    assert s["shadow_rsi2_2_to_lt5"][0.0]["n"] == 0
    assert s["all"][0.0]["distinct_days"] == 1
    assert s["all"][0.0]["day_block_ci95"] is None
    assert s["all"][0.0]["turnover_known"] == 0
