import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from raking import backtest_bse_rejected_diagnostic as diag
from raking.backtest_download_provider import Provider, ProviderError


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def blob(value):
    raw = encode(value)
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw, usedforsecurity=False).hexdigest()


def row(stamp, price=123456.7):
    return [stamp, price, price, price, price, 987654, 555555]


class FakeStore:
    def __init__(self):
        self.checks, self.reads = [], []
        self.files = {}
        self.state = dict(schema=2, segment="index_options", status="in_progress",
                          generation=diag.GENERATION, symbol_index=2, plan_tasks=47269,
                          pages=473, page=51, task_index=25, tasks=diag.BASE_TASKS,
                          batch_count=diag.BASE_BATCHES)
        self.files[f"{diag.ROOT}/manifest.json"] = self.state
        self.pins = []
        for n, _, offset, count, page, _, cohort, entries in diag.PINS:
            batch_path = f"{diag.ROOT}/batches/{n:07d}/manifest.json"
            plan_path = f"{diag.PLAN_PREFIX}/{page:05d}.json"
            planned = self.files.setdefault(plan_path, {"tasks": [{} for _ in range(100)]})
            batch = dict(schema=2, segment="index_options", batch=n, first_task_offset=offset,
                         task_count=count, entries=[{} for _ in range(count)])
            selections = []
            for index, side, _ in entries:
                task = dict(segment="index_options", symbol="SENSEX", source="upstox_expired_v2",
                            interval="day", status="ready", option_type=side,
                            key=f"BSE_FO|{n}_{side}|01-10-2024", start="2019-01-01",
                            end="2024-10-01", expiry="2024-10-01", strike=123456.0)
                ident = diag.stable(task)
                batch["entries"][index] = dict(status="unavailable", rows=0,
                                               reason="invalid_daily_timestamp", task=task, id=ident)
                planned["tasks"][(offset-diag.PLAN_START)%100 + index] = task.copy()
                selections.append((index, side, ident))
            self.files[batch_path] = batch
            self.files[plan_path] = planned
            self.pins.append((n, blob(batch), offset, count, page, None, cohort, tuple(selections)))
        # Adjacent pinned batches can share an immutable plan page. Hash the
        # fully populated synthetic page once all entries have been inserted.
        self.pins = [(n, bsha, offset, count, page,
                      blob(self.files[f"{diag.PLAN_PREFIX}/{page:05d}.json"]), cohort, picks)
                     for n, bsha, offset, count, page, _, cohort, picks in self.pins]

    def patches(self):
        return patch.object(diag, "BASE_BLOB", blob(self.state)), patch.object(diag, "PINS", tuple(self.pins))

    def require_marker(self, *, same_run):
        self.checks.append(same_run)
        if not same_run:
            raise AssertionError("same-run proof required")

    def read_bytes(self, path):
        self.reads.append(path)
        return encode(self.files[path])

    def write_json(self, *args, **kwargs):
        raise AssertionError("no diagnostic writes")


class OfflineProvider(Provider):
    calls, replies = [], []

    def __init__(self, token):
        super().__init__(token, today="2024-10-02", session=SimpleNamespace())

    def _api_data(self, path, params=None):
        self.calls.append(path)
        if self.replies:
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return {"candles": reply}
        return {"candles": [row("2024-09-30T09:15:00+05:30")]}


class TestBseRejectedDiagnostic(unittest.TestCase):
    def setUp(self):
        OfflineProvider.calls, OfflineProvider.replies = [], []
        self.store = FakeStore()

    def run_diagnostic(self):
        a, b = self.store.patches()
        with a, b:
            return diag.run_probes(self.store, OfflineProvider, "PRIVATE_TOKEN")

    def test_exact_sample_bounded_route_no_raw_values_or_writes(self):
        out = self.run_diagnostic()
        self.assertEqual(len(OfflineProvider.calls), 16)
        self.assertEqual(out["logical_gets"], 16)
        self.assertEqual(out["nonempty_responses"], 16)
        self.assertTrue(out["sample_clock_gate_pass"])
        self.assertEqual(self.store.checks, [True] * 18)
        self.assertEqual(self.store.reads.count(f"{diag.ROOT}/manifest.json"), 2)
        self.assertTrue(all(p.startswith("/v2/expired-instruments/historical-candle/BSE_FO%7C")
                            and p.endswith("/day/2024-10-01/2024-09-04")
                            for p in OfflineProvider.calls))
        self.assertEqual(len(set(OfflineProvider.calls)), 16)
        for value in ("BSE_FO", "2024-09-30", "PRIVATE_TOKEN", "123456.7", "987654", "555555"):
            self.assertNotIn(value, json.dumps(out))
        self.assertEqual(len(self.store.reads), 18)

    def test_mixed_duplicate_outside_fractional_and_empty_fail_gate(self):
        OfflineProvider.replies = [
            [row("2024-09-30T09:15:00+05:30"), row("2024-09-30T00:00:00+05:30")],
            [row("2024-09-30T09:15:00+05:30"), row("2024-09-30T03:45:00Z")],
            [row("2024-09-03T09:15:00+05:30")],
            [row("2024-09-30T09:15:00.010+05:30")], [],
            [row("2024-09-30T09:15:00")],
            [row("2024-09-30T03:30:00+05:30")],
        ]
        out = self.run_diagnostic()
        self.assertFalse(out["sample_clock_gate_pass"])
        self.assertEqual(out["uniform_session_open_probes"], 9)
        self.assertEqual(out["empty_responses"], 1)
        self.assertEqual(out["probes"][0]["distinct_clock_local_date_count"], 1)
        self.assertEqual(out["probes"][1]["same_clock_extra_row_count"], 1)
        self.assertEqual(out["probes"][2]["outside_requested_date_count"], 1)

    def test_uniform_midnight_not_session_open_evidence(self):
        OfflineProvider.replies = [[row("2024-09-30T00:00:00+05:30")] for _ in range(16)]
        out = self.run_diagnostic()
        self.assertEqual(out["nonempty_responses"], 16)
        self.assertEqual(out["uniform_session_open_probes"], 0)
        self.assertFalse(out["sample_clock_gate_pass"])

    def test_checkpoint_changes_after_probe_invalidate_result(self):
        orig = self.store.read_bytes

        def drift(path):
            if path.endswith("/index_options/manifest.json") and path in self.store.reads:
                self.store.state["tasks"] += 1
            return orig(path)

        with patch.object(self.store, "read_bytes", side_effect=drift):
            with self.assertRaises(ValueError):
                self.run_diagnostic()
        self.assertEqual(len(OfflineProvider.calls), 16)

    def test_missing_instrument_explicit_not_evidence(self):
        OfflineProvider.replies = [ProviderError("instrument_unavailable", fatal=False)]
        out = self.run_diagnostic()
        self.assertEqual(out["instrument_unavailable"], 1)
        self.assertFalse(out["sample_clock_gate_pass"])
        self.assertEqual(len(OfflineProvider.calls), 16)

    def test_rate_limit_stops_without_second_probe(self):
        OfflineProvider.replies = [ProviderError("upstox_rate_limited", retryable=True)]
        with self.assertRaises(ProviderError):
            self.run_diagnostic()
        self.assertEqual(len(OfflineProvider.calls), 1)

    def test_root_pin_mismatch_prevents_any_provider_calls(self):
        a, b = self.store.patches()
        self.store.state["tasks"] += 1
        with a, b, self.assertRaises(ValueError):
            diag.run_probes(self.store, OfflineProvider, "PRIVATE_TOKEN")
        self.assertEqual(OfflineProvider.calls, [])

    def test_previous_checkpoint_even_when_rehashed_fails_before_calls(self):
        self.store.state.update(tasks=42769, batch_count=1719, page=45)
        with self.assertRaises(ValueError):
            self.run_diagnostic()
        self.assertEqual(OfflineProvider.calls, [])

    def test_plan_pin_mismatch_prevents_any_provider_calls(self):
        a, b = self.store.patches()
        page = self.store.pins[-1][4]
        self.store.files[f"{diag.PLAN_PREFIX}/{page:05d}.json"]["tasks"][0] = {"unexpected": 1}
        with a, b, self.assertRaises(ValueError):
            diag.run_probes(self.store, OfflineProvider, "PRIVATE_TOKEN")
        self.assertEqual(OfflineProvider.calls, [])

    def test_rejected_entry_pin_mismatch_prevents_provider_calls(self):
        a, b = self.store.patches()
        n, _, _, _, _, _, _, selections = self.store.pins[0]
        self.store.files[f"{diag.ROOT}/batches/{n:07d}/manifest.json"]["entries"][selections[0][0]]["rows"] = 1
        with a, b, self.assertRaises(ValueError):
            diag.run_probes(self.store, OfflineProvider, "PRIVATE_TOKEN")
        self.assertEqual(OfflineProvider.calls, [])

    def test_repin_wrong_plan_task_does_not_bypass_identity(self):
        n, bsha, offset, count, page, _, cohort, picks = self.store.pins[0]
        plan = self.store.files[f"{diag.PLAN_PREFIX}/{page:05d}.json"]
        at = (offset-diag.PLAN_START)%100 + picks[0][0]
        plan["tasks"][at]["symbol"] = "NIFTY"
        self.store.pins[0] = n, bsha, offset, count, page, blob(plan), cohort, picks
        with self.assertRaises(ValueError):
            self.run_diagnostic()
        self.assertEqual(OfflineProvider.calls, [])

    def test_missing_marker_before_reads(self):
        with patch.object(self.store, "require_marker", side_effect=ValueError("proof missing")):
            with self.assertRaises(ValueError):
                self.run_diagnostic()
        self.assertEqual(self.store.reads, [])
        self.assertEqual(OfflineProvider.calls, [])

    def test_oversize_response_stops(self):
        OfflineProvider.replies = [[row("2024-09-30T09:15:00+05:30")] * 501]
        with self.assertRaises(ValueError):
            self.run_diagnostic()
        self.assertEqual(len(OfflineProvider.calls), 1)

    def test_nonworkflow_main_fails(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(diag.main(), 1)

    def test_dispatch_workflow_diagnostic_only(self):
        text = (Path(__file__).resolve().parents[1] / ".github/workflows/private-backtest-download.yml").read_text()
        self.assertEqual(text.count("inputs.segment != 'diagnose_bse_rejected_windows'"), 2)
        self.assertIn("inputs.segment == 'diagnose_bse_rejected_windows' || inputs.segment == 'diagnose_index_clock_conflicts') && !inputs.verify_only && inputs.verify_offset == 0", text)
        self.assertIn("diagnose_bse_rejected_windows) python -m raking.backtest_bse_rejected_diagnostic ;;", text)
        self.assertIn("group: private-backtest-data", text)
        self.assertIn("cancel-in-progress: false", text)


if __name__ == "__main__":
    unittest.main()
