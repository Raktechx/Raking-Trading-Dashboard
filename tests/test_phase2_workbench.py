"""Paper workbench contract, evidence boundaries, expiry payoff arithmetic."""
import unittest
from datetime import datetime, timezone
from copy import deepcopy

from raking.phase2_workbench import build_workbench, payoff_svg
from raking.staging_snapshot import build_staging_snapshot, StagingSnapshotError

NOW = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)


def record(side="CE", **kwargs):
    return {"id":"fixture", "index":"NIFTY","group":"INDEX","side":side,"day":"2026-12-24",
            "signal_time":"10:00","expiry":"2026-12-31","strike":26000,"option":"NIFTY 26000 "+side,
            "entry":26000,"sl":25990 if side=="CE" else 26010,"tp":26020 if side=="CE" else 25980,
            "opt_entry":100,"opt_sl":90,"opt_tp":120,"lot_size":65,"result":"OPEN",
            "conditions":{"trend":True,"volume":False},"grade":"A","score":80,**kwargs}


class TestWorkbench(unittest.TestCase):
    def test_long_calls_and_puts(self):
        for side in ("CE","PE"):
            with self.subTest(side=side):
                snap = build_staging_snapshot({"fixture":record(side)}, generated_at=NOW)
                before = deepcopy(snap)
                detail = build_workbench(snap)["fixture"]
                payoff = detail["payoff"]
                self.assertEqual(payoff["status"], "modeled")
                self.assertEqual(payoff["max_loss_premium"],6500)
                self.assertGreater(payoff["modeled_zero_exit_loss"],6500)
                self.assertEqual(payoff["gross_break_even"],26100 if side=="CE" else 25900)
                self.assertGreater((payoff["net_break_even"]-payoff["gross_break_even"])*(1 if side=="CE" else -1),0)
                at_be = min(payoff["points"],key=lambda p:abs(p["underlying"]-payoff["net_break_even"]))
                self.assertAlmostEqual(at_be["net"],0,places=5)
                self.assertEqual(detail["price_levels"]["target_r"],[2.0])
                self.assertEqual(detail["contract"]["target_r"],[2.0])
                self.assertEqual(snap,before)
                self.assertTrue(payoff_svg(payoff).startswith("<svg"))
                self.assertNotIn("<script",payoff_svg(payoff))
                self.assertIsNone(payoff["current_mark"])
                self.assertEqual({c["name"]:c["status"] for c in detail["conditions"]},{"trend":"met","volume":"failed"})
                self.assertTrue(all(c["value"] is None and c["threshold"] is None for c in detail["conditions"]))

    def test_missing_and_blocked_not_claimed_as_alerted(self):
        snap = build_staging_snapshot({"fixture":record(blocked=True,block_reason="Recorded gate",opt_entry=None)},generated_at=NOW)
        data = build_workbench(snap)["fixture"]
        self.assertEqual(data["payoff"]["status"],"unavailable")
        self.assertIsNone(data["numeric_score_breakdown"])
        self.assertEqual(data["timeline"][1]["event"],"blocked")
        self.assertEqual(data["timeline"][2]["event"],"alert delivery unavailable")
        self.assertIn("Payoff unavailable",payoff_svg(data["payoff"]))
        snap["signals"]["fixture"]["side"]="SELL"
        with self.assertRaises(StagingSnapshotError):
            build_workbench(snap)

    def test_equity_not_option_and_unattainable_put_break_even(self):
        swing = {"pending":[{"sym":"ABC","signal":"2026-12-24","limit":100}],"open":[],"closed":[]}
        snapshot=build_staging_snapshot({"fixture": record("PE", strike=50, option="NIFTY 50 PE")},swing,generated_at=NOW)
        projected=build_workbench(snapshot)
        self.assertIsNone(projected["fixture"]["payoff"]["net_break_even"])
        equity=next(v for v in projected.values() if v["instrument_kind"]=="equity_swing")
        self.assertEqual(equity["payoff"]["reason"],"equity_not_option")
        self.assertIsNone(equity["contract"]["lot_value"])

    def test_invalid_svg_dimensions(self):
        with self.assertRaises(ValueError):
            payoff_svg({"points":[]},width=0)
