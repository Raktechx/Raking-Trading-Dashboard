"""Tier tracker cost and provenance regressions; no live data or network."""
import unittest
from datetime import date

from raking import costs, tiertrack


class TierTrackCostTests(unittest.TestCase):
    def trade(self, day):
        return {
            "day": day, "tier": "Strong", "lot_size": 50,
            "itm_premium": 100.0, "t_opt_exit": 110.0,
            "t_src": "quote", "t_pnl": None, "blocked": False,
        }

    def test_pnl_uses_trade_date_cost_schedule(self):
        s = self.trade("2026-12-10")
        expected = round((110.0 - 100.0) * 50 - costs.opt_charges(100.0, 110.0, 50, date(2026, 12, 10)), 2)
        self.assertEqual(tiertrack.pnl(s), expected)

    def test_pnl_uses_exit_date_for_sell_side_stt(self):
        s = self.trade("2026-12-31")
        s["t_exit_day"] = "2027-01-01"
        expected = round((110.0 - 100.0) * 50 - costs.opt_charges(100.0, 110.0, 50, date(2027, 1, 1)), 2)
        entry_date_result = round((110.0 - 100.0) * 50 - costs.opt_charges(100.0, 110.0, 50, date(2026, 12, 31)), 2)
        self.assertNotEqual(expected, entry_date_result)
        self.assertEqual(tiertrack.pnl(s), expected)

    def test_pnl_returns_unknown_for_missing_or_invalid_date(self):
        s = self.trade("not-a-date")
        self.assertIsNone(tiertrack.pnl(s))

    def test_summary_separates_premium_sources(self):
        saved = {}
        for i, src in enumerate(("quote", "candle", "est")):
            saved[str(i)] = {
                "day": "2026-12-10", "tier": "Strong", "t_src": src,
                "t_pnl": 10.0, "blocked": False,
            }
        summary = tiertrack.summary(saved)
        self.assertIn("quote-derived: 1", summary)
        self.assertIn("candle-derived: 1", summary)
        self.assertIn("delta-estimated: 1", summary)
        self.assertIn("not confirmed fills", summary)


if __name__ == "__main__":
    unittest.main()
