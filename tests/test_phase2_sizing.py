"""Offline sizing arithmetic and conservative risk invariants."""
from datetime import date
import unittest

from raking.costs import opt_charges
from raking.phase2_sizing import calculate_sizing, fee_coefficients

DAY = date(2026, 12, 24)


class TestSizing(unittest.TestCase):
    def test_coefficients_match_shared_costs(self):
        for symbol in ("NIFTY","SENSEX","BANKEX","RELIANCE"):
            for d in (date(2024,10,1),DAY,date(2027,1,1)):
                rates=fee_coefficients(d,symbol=symbol)
                for buy,sell,qty in ((100,0,65),(12.5,25.1,1000),(1000,987.5,30)):
                    self.assertAlmostEqual(rates["fixed"]+qty*(buy*rates["buy_rate"]+sell*rates["sell_rate"]),
                                           opt_charges(buy,sell,qty,d,symbol=symbol))

    def test_floor_sizing_risk_and_break_even(self):
        for cap in (0,5000,100000,500000):
            for risk in (0,1,2,25,100):
                for px in (1,100,500):
                    result=calculate_sizing(cap,risk,px,65,DAY,symbol="NIFTY")
                    n=result["lots_allowed"]
                    self.assertGreaterEqual(n,0)
                    self.assertEqual(result["quantity"],n*65)
                    budget=min(cap,cap*risk/100)
                    self.assertLessEqual(result["max_loss"],budget)
                    next_qty=(n+1)*65
                    next_loss=px*1.005*next_qty+opt_charges(px*1.005,0,next_qty,DAY,symbol="NIFTY")
                    self.assertGreater(next_loss,budget)
                    if n:
                        be=result["break_even_premium"]
                        q=result["quantity"]
                        self.assertAlmostEqual((be*.995-px*1.005)*q-opt_charges(px*1.005,be*.995,q,DAY,symbol="NIFTY"),0)
                        self.assertGreater(result["cost_drag"],0)
                    else:
                        self.assertIsNone(result["break_even_premium"])
                        self.assertEqual(result["cost_drag"],0)
                    self.assertEqual(result["policy_option_lots"],1)
                    self.assertEqual(result["policy_swing_quantity"],10)

    def test_boundary_not_over_budget_due_to_float(self):
        paid=100*1.005
        budget=paid*65+opt_charges(paid,0,65,DAY,symbol="NIFTY")
        self.assertEqual(calculate_sizing(budget,100,100,65,DAY,symbol="NIFTY")["lots_allowed"],1)
        self.assertEqual(calculate_sizing(budget-.01,100,100,65,DAY,symbol="NIFTY")["lots_allowed"],0)

    def test_invalid_inputs(self):
        for cap,risk,premium,lot in ((-1,1,100,65),(100,101,100,65),(100,1,0,65),(100,1,100,1.5),
                                     (float("nan"),1,100,65),(100,1,100,True)):
            with self.assertRaises(ValueError):
                calculate_sizing(cap,risk,premium,lot,DAY,symbol="NIFTY")
        with self.assertRaises(ValueError):
            calculate_sizing(1000,1,100,65,date(2024,9,1),symbol="SENSEX")
