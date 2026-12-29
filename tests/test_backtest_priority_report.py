"""Synthetic no-network/no-private-data checks."""
import io
import json
import unittest
from contextlib import redirect_stdout
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from raking import backtest_priority_report as p

ANCHOR = date(2026, 12, 29)


def task(symbol="ZZZ", strike="100", expiry="2026-12-31", status="ready"):
    return dict(symbol=symbol, strike=strike, expiry=expiry, status=status,
                option_type="CE", segment="stock_options", start="2019-01-01",
                end="2026-12-29")


def latest_bars(px=100):
    return {ANCHOR-timedelta(days=i): (p.Decimal(px), p.Decimal(100)) for i in range(1, 25)}


def fixture():
    symbols = [{"symbol": "ZZZ"}, {"symbol": "UNKNOWN"}]
    tasks = [task(), task(strike="105"), task(strike=None, expiry=None, status="unavailable")]
    entry = dict(id=p.stable(tasks[0]), task=tasks[0], status="priced", rows=2,
                 first_date="2026-12-28", last_date="2026-12-29")
    batch = dict(schema=2, segment="stock_options", batch=0, previous_hash=None,
                 first_task_offset=0, task_count=1, entries=[entry])
    m = dict(schema=2, segment="stock_options", status="in_progress", end=ANCHOR.isoformat(),
             universe_path=p.ROOT+"/universe.json", universe_hash=p.stable(symbols),
             universe_count=2, completed_plans=[], symbol_index=0, generation="opaque",
             pages=1, plan_tasks=3, page=0, task_index=1, tasks=1, priced=1,
             missing=0, existing=0, rows=2, batch_count=1, batch_tip=p.stable(batch))
    files = {"/"+p.ROOT+"/manifest.json":m, "/"+p.ROOT+"/universe.json":{"universe":symbols},
             "/"+p.ROOT+"/plans/00000-opaque/00000.json":{"tasks":tasks},
             "/"+p.ROOT+"/batches/0000000/manifest.json":batch}
    return m, files


class PriorityReportTests(unittest.TestCase):
    def test_tiers_top50_unknown_and_tied_deterministic(self):
        syms = [f"S{i:02d}" for i in range(52)]
        bars = {s: latest_bars() for s in syms[:-1]}
        tiers = p.rank_symbols(syms, bars, ANCHOR)
        self.assertEqual(list(tiers.values()).count("top50_ranked"),50)
        self.assertEqual(tiers["S50"],"other_ranked")
        self.assertEqual(tiers["S51"],"liquidity_unknown")

    def test_reference_strictly_before_expiry(self):
        expiry = "2026-12-22"
        bars = {"ZZZ":{date(2026,12,21):(p.Decimal(100),p.Decimal(10)),
                       date(2026,12,22):(p.Decimal(900),p.Decimal(1000))}}
        tasks = [task(strike=str(v),expiry=expiry) for v in [70,80,90,100,110,120,130,900]]
        labels = p.classify(tasks,{"ZZZ":"top50_ranked"},bars,ANCHOR)
        self.assertEqual([x[1] for x in labels].count("near_grid"),5)
        self.assertEqual(labels[7][1],"outside_near_grid")
        self.assertEqual(labels[3][3],"p1_candidate")

    def test_missing_and_unavailable_not_discarded(self):
        labels=p.classify([task(),task(strike=None,expiry=None,status="unavailable")],
                          {"ZZZ":"liquidity_unknown"},{},ANCHOR)
        self.assertEqual(labels[0][1],"reference_unknown")
        self.assertEqual(labels[1][1],"not_fetchable")
        self.assertTrue(all(x[3]=="p2_or_unclassified" for x in labels))

    def test_future_archive_rows_excluded_and_duplicate_rejected(self):
        body="sym,date,close,volume\nZZZ,2026-12-28,5,7\nZZZ,2026-12-29,100,100\n"
        with patch("builtins.open",return_value=io.StringIO(body)):
            bars=p.read_reference(Path("fake.csv"),{"ZZZ"},ANCHOR)
        self.assertEqual(len(bars["ZZZ"]),1)
        with patch("builtins.open",return_value=io.StringIO(body+"ZZZ,2026-12-28,5,7\n")):
            with self.assertRaises(ValueError):
                p.read_reference(Path("fake.csv"),{"ZZZ"},ANCHOR)

    def test_cli_report_and_tamper(self):
        m,files=fixture()
        def read(path,**_): return json.dumps(files[str(path)])
        args=["--snapshot","/","--manifest-sha256","0"*64,"--archive","archive.csv",
              "--archive-sha256","0"*64,"--anchor",ANCHOR.isoformat()]
        with patch.object(Path,"read_text",read), patch.object(p,"verified_file"), \
             patch.object(p,"read_reference",return_value={"ZZZ":latest_bars()}):
            out=io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(p.main(args),0)
            data=json.loads(out.getvalue())
            self.assertEqual(data["plans_undiscovered"],1)
            self.assertFalse(data["total_denominator_known"])
            self.assertEqual(data["discovered_tasks"],3)
            self.assertEqual(data["p1_candidate_tasks_discovered"],2)
            self.assertEqual(data["p1_candidate_processed"],1)
            self.assertFalse(data["research_ready"])
            self.assertEqual(sum(x["tasks"] for x in data["cells"]),3)
            self.assertNotIn("ZZZ",out.getvalue())
            files["/"+p.ROOT+"/batches/0000000/manifest.json"]["entries"][0]["id"]="x"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(p.main(args),1)

    def test_hash_file_refuses_mismatch(self):
        with patch.object(Path,"open",return_value=io.BytesIO(b"test")):
            with self.assertRaises(ValueError):
                p.verified_file(Path("fake"),"0"*64)


if __name__ == "__main__":
    unittest.main()
