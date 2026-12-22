"""Report integrity regression tests; no live data or network."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from raking import reports


class ReportIntegrityTests(unittest.TestCase):
    def frame(self, r, pnl):
        return pd.DataFrame({
            "day": ["2026-01-%02d" % (i + 1) for i in range(len(r))],
            "name": ["TEST"] * len(r), "side": ["BUY"] * len(r),
            "tier": ["Strong"] * len(r), "result": ["SL"] * len(r),
            "r": r, "pnl": pnl,
        })

    def test_first_loss_counts_from_zero(self):
        with patch.object(reports, "_trades", return_value=self.frame([-2., 1.], [-100., 50.])):
            page = reports.segment({}, "Index options")
        self.assertIn("-2.0 R", page)

    def test_partial_pnl_not_reported_as_complete(self):
        with patch.object(reports, "_trades", return_value=self.frame([1., -1.], [100., None])):
            page = reports.segment({}, "Index options")
        self.assertIn("1/2 with net P&amp;L", page)
        self.assertIn("<div class='l'>Net P&L</div><div class='v '>—", page)

    def test_missing_r_not_a_loss_or_zero(self):
        with patch.object(reports, "_trades", return_value=self.frame([None], [None])):
            page = reports.segment({}, "Index options")
        self.assertIn("0/1 trades with R", page)
        self.assertIn("Max drawdown</div><div class='v '>—", page)

    def test_closed_trades_with_missing_or_invalid_r_remain_counted(self):
        saved = {
            str(i): {
                "blocked": False, "result": "TP", "r": value, "index": "NIFTY",
                "side": "CE", "day": "2026-01-%02d" % (i + 1),
            }
            for i, value in enumerate((None, float("nan"), "invalid"))
        }
        with patch.object(reports.analysis, "net_pnl", return_value=123.0):
            trades = reports._trades(saved, "Index options")
            page = reports.segment(saved, "Index options")
        self.assertEqual(len(trades), 3)
        self.assertTrue(trades.r.isna().all())
        self.assertIn("0/3 trades with R", page)
        self.assertIn("Trades</div><div class='v '>3", page)

    def test_closed_swing_trades_with_missing_or_invalid_return_remain_counted(self):
        records = {
            "closed": [
                {"ret": None, "entry": 100, "sl": 90, "sym": "AAA", "signal": "2026-01-01", "why": "STOP"},
                {"ret": float("nan"), "entry": 100, "sl": 90, "sym": "BBB", "signal": "2026-01-02", "why": "TARGET"},
                {"ret": "invalid", "entry": 100, "sl": 90, "sym": "CCC", "signal": "2026-01-03", "why": "TIME"},
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "pullback_signals.json").write_text(json.dumps(records), encoding="utf-8")
            with patch.object(reports.config, "DATA_DIR", Path(tmp)):
                trades = reports._swing_trades()
                page = reports.segment({}, "Swing trades")
        self.assertEqual(len(trades), 3)
        self.assertTrue(trades.r.isna().all())
        self.assertIn("0/3 trades with R", page)
        self.assertIn("Trades</div><div class='v '>3", page)
        self.assertIn("Swing costs are not verified", page)

    def test_empty(self):
        with patch.object(reports, "_trades", return_value=pd.DataFrame()):
            self.assertIn("No closed", reports.segment({}, "Index options"))


if __name__ == "__main__":
    unittest.main()
