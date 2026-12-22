from datetime import date
import pytest
from raking.costs import (stt_opt_rate, stt_fut_rate, opt_charges, fut_charges,
                          opt_charges_detail, fut_charges_detail, lot_size, lot_source)

def test_stt_steps():
    assert stt_opt_rate(date(2024, 9, 30)) == 0.000625
    assert stt_opt_rate(date(2024, 10, 1)) == 0.0010
    assert stt_opt_rate(date(2026, 3, 31)) == 0.0010
    assert stt_opt_rate(date(2026, 4, 1)) == 0.0015
    assert stt_fut_rate(date(2026, 3, 31)) == 0.0002
    assert stt_fut_rate(date(2026, 4, 1)) == 0.0005

def test_charges_rise_after_apr2026():
    assert opt_charges(100, 120, 25, date(2026, 4, 2)) > opt_charges(100, 120, 25, date(2026, 3, 30))
    assert fut_charges(25000, 25100, 25, date(2026, 4, 2)) > fut_charges(25000, 25100, 25, date(2026, 3, 30))

def test_itemised_reconciles():
    for detail, total in [
        (opt_charges_detail(100, 120, 25, date(2026, 4, 2)), opt_charges(100, 120, 25, date(2026, 4, 2))),
        (fut_charges_detail(25000, 25100, 25, date(2026, 4, 2)), fut_charges(25000, 25100, 25, date(2026, 4, 2))),
    ]:
        assert set(detail) >= {"brokerage", "stt", "exchange", "stamp", "gst", "total"}
        assert sum(v for k, v in detail.items() if k != "total") == pytest.approx(detail["total"])
        assert detail["total"] == pytest.approx(total)

def test_invalid_inputs_rejected():
    with pytest.raises(ValueError):
        opt_charges(float("nan"), 120, 25, date(2026, 4, 2))
    with pytest.raises(ValueError):
        fut_charges(25000, 25100, 0, date(2026, 4, 2))

def test_lot_history_expiry_based():
    # Dec-2026 Sensex expiry stays 20 even traded after 30 Oct 2026;
    # Jan-2027+ expiry is 25 (BSE Notice 20260930-58).
    assert lot_size("SENSEX", date(2026, 12, 31)) == 20
    assert lot_size("SENSEX", date(2027, 1, 7)) == 25
    assert "20260930-58" in lot_source("SENSEX", date(2027, 1, 7))
    assert lot_size("NIFTY", date(2026, 12, 29)) == 65
    assert lot_size("BANKNIFTY", date(2026, 12, 30)) == 30
    assert lot_size("UNKNOWN", date(2026, 1, 1)) is None
    assert lot_size("SENSEX", None) is None
