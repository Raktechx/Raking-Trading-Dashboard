from datetime import date
from raking.costs import stt_opt_rate, stt_fut_rate, opt_charges, fut_charges, lot_size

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

def test_lot_history():
    assert lot_size("SENSEX", date(2026, 12, 30)) == 20
    assert lot_size("SENSEX", date(2026, 12, 31)) == 25
    assert lot_size("UNKNOWN", date(2026, 1, 1)) is None
