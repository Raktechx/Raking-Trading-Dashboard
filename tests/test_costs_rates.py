from datetime import date

from raking.costs import opt_charges_detail, fut_charges_detail, SEBI_FEE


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
