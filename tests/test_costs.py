from datetime import date
import pytest
from raking.costs import (stt_opt_rate, stt_fut_rate, exch_opt_rate, opt_charges,
                          fut_charges, opt_charges_detail, fut_charges_detail,
                          lot_size, lot_source)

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

def test_bse_exchange_rate_date_step():
    # WP9 #56: BSE Sensex/Bankex options 0.0325% to 31 Dec 2026,
    # 0.0355% from 1 Jan 2027; NSE symbols keep the NSE rate.
    assert exch_opt_rate(date(2026, 12, 31), "SENSEX") == 0.000325
    assert exch_opt_rate(date(2027, 1, 1), "SENSEX") == 0.000355
    assert exch_opt_rate(date(2026, 12, 31), "bankex") == 0.000325
    assert exch_opt_rate(date(2026, 12, 31), "NIFTY") == 0.000355299
    assert exch_opt_rate(date(2026, 12, 31)) == 0.000355299
    assert exch_opt_rate(date(2027, 1, 1), "NIFTY") == 0.000355299
    # Verified BSE rate starts 1 Oct 2024 (BSE notice 20240927-37);
    # earlier BSE dates fail closed, never extrapolate.
    assert exch_opt_rate(date(2024, 10, 1), "SENSEX") == 0.000325
    with pytest.raises(ValueError):
        exch_opt_rate(date(2024, 9, 30), "SENSEX")
    with pytest.raises(ValueError):
        opt_charges(100, 120, 20, date(2024, 9, 30), symbol="BANKEX")

def test_sensex_charges_use_bse_rate():
    d = date(2026, 12, 23)
    detail = opt_charges_detail(100, 120, 20, d, symbol="SENSEX")
    assert detail["exchange"] == pytest.approx(0.000325 * 220 * 20)
    # GST base follows the lower BSE exchange charge.
    assert detail["gst"] == pytest.approx(0.18 * (80.0 + detail["exchange"] + detail["sebi"]))
    assert sum(v for k, v in detail.items() if k != "total") == pytest.approx(detail["total"])
    # Default (no symbol) is unchanged NSE behaviour, and SENSEX is cheaper
    # than the old NSE proxy until 31 Dec 2026.
    assert opt_charges(100, 120, 20, d) > opt_charges(100, 120, 20, d, symbol="SENSEX")
    # From 1 Jan 2027 the BSE rate steps up.
    assert (opt_charges(100, 120, 25, date(2027, 1, 4), symbol="SENSEX")
            > opt_charges(100, 120, 25, date(2026, 12, 31), symbol="SENSEX"))
