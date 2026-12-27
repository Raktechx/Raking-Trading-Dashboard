from datetime import date
import hashlib
import json
import unittest
from unittest.mock import patch

from raking.backtest_timestamp_diagnostic import (
    ROOT, main, run_probe, select_probe_task, timestamp_summary,
)

def row(ts):
    return [ts, 123456.7, 123456.7, 123456.7, 123456.7, 999999, 555555]

class FakeStore:
    def __init__(self):
        self.checks = []
        self.task = {"id":"fake-task", "segment":"index_options", "source":"upstox_expired_v2",
                     "interval":"day", "status":"ready", "start":"2019-01-01", "end":"2024-10-03",
                     "expiry":"2024-10-03", "key":"PRIVATE_KEY_DO_NOT_LOG"}
    def require_marker(self, *, same_run):
        self.checks.append(same_run)
    def read_json(self, path):
        if path == ROOT+"/manifest.json":
            return {"schema":2,"segment":"index_options","status":"in_progress"}
        if path == ROOT+"/batches/0000000/manifest.json":
            ident=hashlib.sha256(json.dumps(self.task, sort_keys=True, separators=(",",":"), ensure_ascii=True, allow_nan=False).encode()).hexdigest()
            return {"schema":2,"segment":"index_options","first_task_offset":0,
                    "entries":[{"id":ident,"status":"unavailable","reason":"invalid_daily_timestamp",
                                "rows":0,"task":self.task}]}
        raise AssertionError("unapproved path")
    def write_json(self, *args, **kwargs):
        raise AssertionError("diagnostic writes prohibited")

class FakeProvider:
    def __init__(self, token):
        self.token = token
    def fetch(self, task):
        assert task["start"] == "2024-09-06"
        assert task["end"] == "2024-10-03"
        return self._normalize([row("2024-09-30T09:15:00+05:30")],
                               date(2024,9,6),date(2024,10,3),"day")

class TestTimestampDiagnostic(unittest.TestCase):
    def test_shapes_and_privacy(self):
        result=timestamp_summary([row("2024-09-30T09:15:00+05:30"),
            row("2024-09-30T00:00:00Z"),row("2024-09-30T18:30:00Z"),
            row("2024-09-29T00:00:00"),row("SECRET_PAYLOAD")],
            date(2024,9,30),date(2024,9,30))
        self.assertEqual(result["row_count"],5)
        self.assertEqual(result["valid_timestamp_count"],3)
        self.assertEqual(result["invalid_timestamp_count"],2)
        self.assertEqual(result["duplicate_local_date_count"],1)
        self.assertEqual(result["outside_requested_date_count"],1)
        self.assertEqual(result["date_changed_count"],1)
        out=json.dumps(result)
        for x in ("2024-09-30","SECRET_PAYLOAD","123456.7","999999","555555"):
            self.assertNotIn(x,out)

    def test_bounded_pattern_output(self):
        result=timestamp_summary([row(f"2024-09-30T09:{i:02d}:00+05:30") for i in range(25)],
                                 date(2024,9,30),date(2024,9,30))
        self.assertEqual(len(result["patterns"]),8)
        self.assertEqual(result["other_pattern_count"],17)

    def test_selection_is_bounded_no_mutation(self):
        s=FakeStore()
        task=select_probe_task(s)
        self.assertEqual(task["start"],"2024-09-06")
        self.assertEqual(s.task["start"],"2019-01-01")

    def test_read_only_same_run_proof_and_redaction(self):
        s=FakeStore()
        out=run_probe(s,FakeProvider,"PRIVATE_TOKEN")
        self.assertEqual(s.checks,[True,True])
        self.assertEqual(out["patterns"][0]["ist_clock_seconds"],33300)
        self.assertNotIn("PRIVATE",json.dumps(out))

    def test_reject_unrelated_task(self):
        s=FakeStore()
        s.task["source"]="upstox_listed_v3"
        with self.assertRaises(ValueError):
            select_probe_task(s)

    def test_missing_same_run_marker_does_not_fetch(self):
        s=FakeStore()
        with patch.object(s, 'require_marker', side_effect=ValueError('not verified')):
            with self.assertRaises(ValueError):
                run_probe(s, FakeProvider, 'PRIVATE_TOKEN')

    def test_bad_record_hash_fails_closed(self):
        s=FakeStore()
        original=s.read_json
        def read(path):
            obj=original(path)
            if path.endswith('0000000/manifest.json'):
                obj['entries'][0]['id']='wrong'
            return obj
        with patch.object(s,'read_json',side_effect=read):
            with self.assertRaises(ValueError):
                select_probe_task(s)

    def test_reject_local_execution(self):
        with patch.dict("os.environ",{},clear=True):
            self.assertEqual(main(),1)
