import run_muse_abc_research as m


def test_stats_too_small_and_pf():
    s = m.stats([("2026-12-01", 2.0), ("2026-12-02", -1.0)])
    assert s["n"] == 2 and s["too_small"] and abs(s["pf"] - 2.0) < 1e-9


def test_prospective_requires_fields_and_boundary():
    base = {"group": "STOCK", "created_at": "2026-12-23 12:00:00", "id": "x",
            "index": "ABC", "day": "2026-12-23", "signal_time": "10:00",
            "strike": 100, "side": "CE", "opt_entry": 5.0, "alt_result": "TP",
            "alt_exit_premium": 7.0, "alt_exit_time": "11:00",
            "alt_risk_premium": 2.0, "expiry": "2026-12-31", "lot_size": 50}
    assert m.prospective_count([base]) == 1
    assert m.prospective_count([{**base, "alt_exit_premium": None}]) == 0
    assert m.prospective_count([{**base, "created_at": "2026-12-22 12:00:00"}]) == 0


def test_report_labels_gross_and_unavailable():
    rows = [{"group": "STOCK", "day": "2026-11-16", "grade": "A", "score": 85,
             "alt_result": "TP", "alt_r": 2.0, "blocked": False},
            {"group": "INDEX", "day": "2026-11-17", "index": "NIFTY",
             "result": "SL", "r": -1.0}]
    swing = {"closed": [{"ret": 0.05, "rsi2": 1.0, "why": "TARGET",
                          "exit_date": "2026-12-14"}], "open": [], "pending": [], "log": []}
    text = m.report(rows, swing)
    assert "gross/modelled" in text and "no net claim" in text
    assert "descriptive-only" in text and "overlay P&L unavailable" in text
    assert "edge NOT proven" in text
