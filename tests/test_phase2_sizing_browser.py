"""The actual browser-local JavaScript calculator agrees with the Python paper model."""
from datetime import date
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from raking.phase2_sizing import calculate_sizing, fee_coefficients, build_sizing_context
from raking.staging_snapshot import build_staging_snapshot
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]


class TestSizingBrowser(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for browser calculator parity")
    def test_js_parity(self):
        inputs, expected = [], []
        for symbol in ("NIFTY", "SENSEX", "RELIANCE"):
            for day in (date(2024, 10, 1), date(2026, 12, 24), date(2027, 1, 1)):
                rates = fee_coefficients(day, symbol=symbol)
                for cap, risk, premium, lot in ((0, 1, 100, 65), (10000, 2, 100, 30), (500000, 3, 20, 20),
                                                 (1000000, 100, 12.5, 10)):
                    inputs.append([cap, risk, premium, lot, rates, .5])
                    expected.append(calculate_sizing(cap, risk, premium, lot, day, symbol=symbol))
        js = """const {calculate}=require('./raking/phase2_sizing_ui.js');
const data=JSON.parse(require('fs').readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify(data.map(args=>calculate(...args))));"""
        proc = subprocess.run([shutil.which("node"), "-e", js], input=json.dumps(inputs), cwd=ROOT,
                              capture_output=True, text=True, check=True, timeout=10)
        actual = json.loads(proc.stdout)
        for a, e in zip(actual, expected):
            for key, value in a.items():
                if isinstance(value, float):
                    self.assertAlmostEqual(value, e[key], places=7, msg=key)
                else:
                    self.assertEqual(value, e[key], key)

    def test_context_allowlist_and_absent_capital(self):
        row = {"id": "fixture", "index": "NIFTY", "group": "INDEX", "side": "CE",
               "day": "2026-12-24", "signal_time": "10:00", "expiry": "2026-12-31",
               "strike": 26000, "opt_entry": 100, "opt_sl": 90, "lot_size": 65,
               "result": "OPEN", "private": "never published"}
        snapshot = build_staging_snapshot({"fixture": row}, generated_at=datetime(2026,12,24,6,tzinfo=timezone.utc))
        result = build_sizing_context(snapshot)
        self.assertEqual(len(result["contracts"]), 1)
        self.assertEqual(result["contracts"][0]["premium"], 100)
        self.assertNotIn("capital", json.dumps(result))
        self.assertNotIn("never published", json.dumps(result))
