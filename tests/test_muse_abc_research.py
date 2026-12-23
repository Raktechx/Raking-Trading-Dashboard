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


def _prospective_row(created_at):
    return {"group": "STOCK", "created_at": created_at, "id": "x",
            "index": "ABC", "day": "2026-12-23", "signal_time": "10:00",
            "strike": 100, "side": "CE", "opt_entry": 5.0, "alt_result": "TP",
            "alt_exit_premium": 7.0, "alt_exit_time": "11:00",
            "alt_risk_premium": 2.0, "expiry": "2026-12-31", "lot_size": 50}


def test_prospective_boundary_timezone_aware():
    # Boundary is 2026-12-23T06:04:52Z = 11:34:52 IST.
    assert m.prospective_count([_prospective_row("2026-12-23T06:04:51Z")]) == 0
    assert m.prospective_count([_prospective_row("2026-12-23T06:04:52Z")]) == 1
    assert m.prospective_count([_prospective_row("2026-12-23T06:04:53Z")]) == 1
    assert m.prospective_count([_prospective_row("2026-12-23 11:34:51")]) == 0
    assert m.prospective_count([_prospective_row("2026-12-23 11:34:52")]) == 1
    assert m.prospective_count([_prospective_row("not-a-time")]) == 0


def test_report_protocol_sections():
    rows = [{"group": "STOCK", "day": "2026-11-16", "grade": "A", "score": 75,
             "alt_result": "TP", "alt_r": 2.0, "blocked": True,
             "block_reason": "against Nifty trend (Nifty down); SL too tight: 0.2%"}]
    swing = {"closed": [{"ret": 0.05, "rsi2": 1.0, "why": "TARGET",
                          "exit_date": "2026-12-14", "opt": {"strike": 100}}],
             "open": [], "pending": [], "log": []}
    text = m.report(rows, swing)
    for needle in ("eligible=", "W/L=", "Current-score-derived grade sensitivity",
                   "1/1 STOCK rows lack rules_version", "1 stored-A rows score 70-79",
                   "Multi-label block-reason", "against nifty trend", "sl too tight",
                   "Weekly descriptive rows", "NOT a walk-forward", "10000 resamples", "seed 20261223",
                   "not-blocked (no sent_tg field; delivery unconfirmed)",
                   "Turnover eligibility audit", "unverifiable",
                   "equity-share cohort", "ATM-call overlay cohort"):
        assert needle in text, needle
