from datetime import date

from raking.costs import opt_charges_detail, fut_charges_detail, SEBI_FEE, exch_opt_rate


def test_option_exchange_rate_steps_by_date():
    a = opt_charges_detail(100, 120, 100, date(2024, 9, 30))["exchange"]
    b = opt_charges_detail(100, 120, 100, date(2025, 6, 2))["exchange"]
    c = opt_charges_detail(100, 120, 100, date(2026, 3, 2))["exchange"]
    turnover = 220 * 100
    assert abs(a - 0.0005 * turnover) < 1e-9
    assert abs(b - 0.0003503 * turnover) < 1e-9
    assert abs(c - 0.000355299 * turnover) < 1e-9


def test_sebi_fee_is_ten_rupees_per_crore_both_sides_and_in_gst():
    d = opt_charges_detail(100, 120, 100, date(2026, 12, 23))
    assert abs(d["sebi"] - SEBI_FEE * 220 * 100) < 1e-9
    assert abs(d["gst"] - 0.18 * (d["brokerage"] + d["exchange"] + d["sebi"])) < 1e-9
    f = fut_charges_detail(25000, 25100, 65, date(2026, 12, 23))
    assert abs(f["sebi"] - SEBI_FEE * (25000 + 25100) * 65) < 1e-6
    assert abs(d["total"] - sum(v for k, v in d.items() if k != "total")) < 1e-9


def test_sensex_bse_exchange_rate_steps_2027():
    # WP9 #56 finding 1: BSE Sensex/Bankex 0.0325% to 31 Dec 2026,
    # 0.0355% from 1 Jan 2027; boundary dates exact.
    assert exch_opt_rate(date(2026, 12, 31), "SENSEX") == 0.000325
    assert exch_opt_rate(date(2027, 1, 1), "SENSEX") == 0.000355
    assert exch_opt_rate(date(2026, 12, 23), "sensex") == 0.000325
    assert exch_opt_rate(date(2026, 12, 23), "BANKEX") == 0.000325
    turnover = 220 * 20
    d = opt_charges_detail(100, 120, 20, date(2026, 12, 23), symbol="SENSEX")
    assert abs(d["exchange"] - 0.000325 * turnover) < 1e-9
    # GST base follows the lower BSE exchange charge.
    assert abs(d["gst"] - 0.18 * (d["brokerage"] + d["exchange"] + d["sebi"])) < 1e-9
    assert abs(d["total"] - sum(v for k, v in d.items() if k != "total")) < 1e-9


def test_default_and_nse_symbols_keep_nse_exchange_rate():
    # Backward compatibility: no symbol (existing callers) and NSE
    # symbols keep the NSE table, unchanged by the BSE addition.
    assert exch_opt_rate(date(2026, 12, 23)) == 0.000355299
    assert exch_opt_rate(date(2026, 12, 23), "NIFTY") == 0.000355299
    assert exch_opt_rate(date(2026, 12, 23), "RELIANCE") == 0.000355299
    a = opt_charges_detail(100, 120, 20, date(2026, 12, 23))
    b = opt_charges_detail(100, 120, 20, date(2026, 12, 23), symbol="NIFTY")
    assert a == b
    # SENSEX before 2027 is cheaper than the old NSE proxy (was overstated).
    s = opt_charges_detail(100, 120, 20, date(2026, 12, 23), symbol="SENSEX")
    assert s["exchange"] < a["exchange"] and s["total"] < a["total"]


def test_brokerage_default_is_conservative_rs80():
    # WP9 #56 finding 2: Rs 80 round trip = Rs 40/order, twice the
    # typical Rs 20 flat fee; documented, deliberately kept.
    d = opt_charges_detail(100, 120, 20, date(2026, 12, 23), symbol="SENSEX")
    assert d["brokerage"] == 80.0
