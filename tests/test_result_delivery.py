import pandas as pd

from raking import journal


def test_result_delivery_status_preserves_recorded_states():
    for state in ("pending", "failed", "sent", "unconfirmed"):
        assert journal.result_delivery_status({"result": "TP", "result_state": state}) == state


def test_result_delivery_status_does_not_infer_legacy_delivery():
    assert journal.result_delivery_status({"result": "SL"}) == "legacy-unknown"
    assert journal.result_delivery_status({"result": "TIME", "result_sent": False}) == "legacy-unknown"
    assert journal.result_delivery_status({"result": "TP", "result_sent": True}) == "sent"


def _trade(result, delivery):
    return {
        "seg": "Index", "day": "2026-12-22", "time": "10:05", "name": "NIFTY 26000 CE",
        "tier": "", "side": "CE", "entry": 100.0, "exit": 90.0, "result": result,
        "r": -1.0 if result == "SL" else 1.0, "pnl": -100.0 if result == "SL" else 100.0,
        "note": "", "status": "Sent", "reason": "", "detail": "", "rules": "v1",
        "result_delivery": delivery,
    }


def test_trades_page_shows_result_alert_delivery_for_closed_trades():
    states = ("sent", "failed", "pending", "unconfirmed", "legacy-unknown")
    frame = pd.DataFrame([_trade("TP", state) for state in states])
    page = journal.trades_page(frame)
    assert "Result alert sent" in page
    assert "Result alert failed" in page
    assert "Result alert pending" in page
    assert "Result alert unconfirmed" in page
    assert "Result alert status unknown" in page


def test_trades_page_hides_result_alert_for_open_trades():
    page = journal.trades_page(pd.DataFrame([_trade("OPEN", "sent")]))
    assert "Result alert" not in page


def test_trades_page_accepts_legacy_frames_without_delivery_column():
    frame = pd.DataFrame([_trade("SL", "legacy-unknown")]).drop(columns=["result_delivery"])
    page = journal.trades_page(frame)
    assert "Result alert" not in page
    assert "SL" in page
