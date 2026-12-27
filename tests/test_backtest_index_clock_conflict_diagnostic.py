from datetime import date
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from raking import backtest_index_clock_conflict_diagnostic as diag


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def sha(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw, usedforsecurity=False).hexdigest()


def row(stamp, price=123456.7):
    return [stamp, price, price, price, price, 987654, 555555]


class FakeStore:
    def __init__(self):
        self.checks = []
        self.reads = []
        self.state = {"schema": 2, "segment": "index_options", "status": "in_progress",
                      "tasks": 2800, "batch_count": 112}
        self.batches = {}
        for index, _, reason in diag.PROBES:
            task = {"segment": "index_options", "source": "upstox_expired_v2", "interval": "day",
                    "status": "ready", "option_type": "CE", "key": f"NSE_FO|{index}|01-10-2024",
                    "start": "2019-01-01", "end": "2024-10-01", "expiry": "2024-10-01"}
            entry = {"status": "unavailable", "reason": reason, "rows": 0, "task": task,
                     "id": hashlib.sha256(encode(task)).hexdigest()}
            self.batches[index] = {"schema": 2, "segment": "index_options", "batch": index,
                                   "first_task_offset": index * 25, "task_count": 25,
                                   "entries": [{"reason": "no_observed_candles"}] * 24 + [entry]}

    def pins(self):
        return (patch.object(diag, "BASE_BLOB", sha(encode(self.state))),
                patch.object(diag, "PROBES", tuple(
                    (index, sha(encode(self.batches[index])), reason)
                    for index, _, reason in diag.PROBES)))

    def require_marker(self, *, same_run):
        self.checks.append(same_run)
        if not same_run:
            raise AssertionError("same-run proof required")

    def read_bytes(self, path):
        self.reads.append(path)
        if path == f"{diag.ROOT}/manifest.json":
            return encode(self.state)
        for index, batch in self.batches.items():
            if path == f"{diag.ROOT}/batches/{index:07d}/manifest.json":
                return encode(batch)
        raise AssertionError("unexpected read")

    def write_json(self, *args, **kwargs):
        raise AssertionError("diagnostic writes prohibited")


class FakeProvider:
    calls = []

    def __init__(self, token):
        self.token = token

    def fetch(self, task):
        self.calls.append(task.copy())
        assert task["start"] == "2024-09-04"
        assert task["end"] == "2024-10-01"
        p = row("2024-09-30T09:15:00+05:30")
        rows = ([row("2024-09-30T10:30:00+05:30")] if len(self.calls) == 1 else
                [p, row("2024-09-30T00:00:00+05:30", 123457.0)])
        return self._normalize(rows, date(2024, 9, 4), date(2024, 10, 1), "day")


class TestConflictDiagnostic(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        FakeProvider.calls = []

    def test_two_bounded_probes_no_raw_values_no_write(self):
        p, q = self.store.pins()
        with p, q:
            result = diag.run_probes(self.store, FakeProvider, "PRIVATE_TOKEN")
        self.assertEqual(len(FakeProvider.calls), 2)
        self.assertEqual(self.store.checks, [True, True, True, True])
        self.assertEqual(len(self.store.reads), 3)
        self.assertEqual(result[0]["unsupported_clock_row_count"], 1)
        self.assertEqual(result[1]["distinct_clock_unequal_values_date_count"], 1)
        self.assertEqual(result[1]["distinct_clock_equal_values_date_count"], 0)
        self.assertEqual(result[1]["duplicate_local_date_count"], 1)
        output = json.dumps(result)
        for forbidden in ("NSE_FO", "2024-09-30", "PRIVATE_TOKEN", "123456.7", "987654", "555555"):
            self.assertNotIn(forbidden, output)
        self.assertEqual(self.store.batches[105]["entries"][-1]["task"]["start"], "2019-01-01")

    def test_equal_distinct_clocks_and_same_instant_duplicate(self):
        rows = [row("2024-09-30T09:15:00+05:30"),
                row("2024-09-30T00:00:00+05:30"),
                row("2024-09-30T03:45:00Z"),
                row("2024-09-30T10:12:00"),
                row("INVALID")]
        out = diag.conflict_summary(rows, date(2024, 9, 30), date(2024, 9, 30))
        self.assertEqual(out["distinct_clock_equal_values_date_count"], 1)
        self.assertEqual(out["distinct_clock_unequal_values_date_count"], 0)
        self.assertEqual(out["same_clock_extra_row_count"], 1)
        self.assertEqual(out["unsupported_clock_row_count"], 0)
        self.assertEqual(out["invalid_timestamp_count"], 2)

    def test_response_bound(self):
        with self.assertRaises(ValueError):
            diag.conflict_summary([row("2024-09-30T00:00:00+05:30")] * 501,
                                  date(2024, 9, 30), date(2024, 9, 30))

    def test_root_pin_mismatch_prevents_requests(self):
        p, q = self.store.pins()
        self.store.state["tasks"] = 2825
        with p, q, self.assertRaises(ValueError):
            diag.run_probes(self.store, FakeProvider, "PRIVATE_TOKEN")
        self.assertEqual(FakeProvider.calls, [])

    def test_batch_pin_mismatch_prevents_requests(self):
        p, q = self.store.pins()
        self.store.batches[110]["entries"][-1]["rows"] = 1
        with p, q, self.assertRaises(ValueError):
            diag.run_probes(self.store, FakeProvider, "PRIVATE_TOKEN")
        self.assertEqual(FakeProvider.calls, [])

    def test_reject_bad_task_even_if_fixture_repinned(self):
        self.store.batches[105]["entries"][-1]["task"]["key"] = "BSE_FO|1234|01-10-2024"
        p, q = self.store.pins()
        with p, q, self.assertRaises(ValueError):
            diag.run_probes(self.store, FakeProvider, "PRIVATE_TOKEN")
        self.assertEqual(FakeProvider.calls, [])

    def test_missing_proof_prevents_any_read_or_fetch(self):
        with patch.object(self.store, "require_marker", side_effect=ValueError("proof missing")):
            with self.assertRaises(ValueError):
                diag.run_probes(self.store, FakeProvider, "PRIVATE_TOKEN")
        self.assertEqual(self.store.reads, [])
        self.assertEqual(FakeProvider.calls, [])

    def test_nonworkflow_main_execution_fails(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(diag.main(), 1)

    def test_real_provider_fetch_route_offline(self):
        from types import SimpleNamespace
        from raking.backtest_download_provider import Provider

        calls = []

        class OfflineProvider(Provider):
            def __init__(self, token):
                super().__init__(token, today="2024-10-01", session=SimpleNamespace())

            def _api_data(self, path):
                calls.append(path)
                return {"candles": [row("2024-09-30T00:00:00+05:30")]}

        p, q = self.store.pins()
        with p, q:
            results = diag.run_probes(self.store, OfflineProvider, "PRIVATE_TOKEN")
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(path.startswith("/v2/expired-instruments/historical-candle/") for path in calls))
        self.assertTrue(all(path.endswith("/day/2024-10-01/2024-09-04") for path in calls))
        self.assertEqual([x["row_count"] for x in results], [1, 1])

    def test_workflow_routes_probe_only(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/private-backtest-download.yml").read_text()
        self.assertEqual(workflow.count("inputs.segment != 'diagnose_index_clock_conflicts'"), 2)
        self.assertIn("inputs.segment == 'diagnose_index_clock_conflicts') && !inputs.verify_only && inputs.verify_offset == 0", workflow)
        self.assertIn("diagnose_index_clock_conflicts) python -m raking.backtest_index_clock_conflict_diagnostic", workflow)
        self.assertIn("group: private-backtest-data", workflow)
