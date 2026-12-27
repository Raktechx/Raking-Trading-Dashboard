"""Repair unit tests use synthetic data; no broker or GitHub connection."""
import copy
import json
import os
import unittest
from datetime import date
from unittest.mock import patch

from raking import backtest_download as v1
from raking import backtest_download_batch as batch
from raking import backtest_index_recovery as repair
from raking.backtest_download_provider import ProviderError


class Memory:
    def __init__(self):
        self.data = {}
        self.checked = True
        self.fail = False

    def require_marker(self, *, same_run=False):
        assert same_run
        if not self.checked:
            raise v1.StoreError("marker unavailable")

    def read_bytes(self, path):
        return self.data.get(path)

    def read_json(self, path):
        body = self.read_bytes(path)
        return json.loads(body) if body is not None else None

    def write_json(self, path, obj, *, immutable=False):
        if immutable and path in self.data:
            assert self.read_json(path) == obj
        self.data[path] = json.dumps(obj, sort_keys=True).encode()

    def commit_batch(self, files, *, cursor_path, expected_cursor):
        if self.fail:
            raise v1.StoreError("synthetic ref conflict")
        assert self.read_json(cursor_path) == expected_cursor
        for p, content in files.items():
            if p != cursor_path and p in self.data:
                assert self.data[p] == content
        self.data.update(files)


class Provider:
    def __init__(self, replay=False):
        self.replay = replay
        self.calls = []
        self.reject = False
        self.fatal = False

    def universe(self, segment):
        return [{"symbol":"FIXTURE"}]

    def list_tasks(self, segment, start, end, *, universe=None):
        for i in range(1,6):
            yield dict(segment=segment, source="upstox_expired_v2",
                       key=f"NSE_FO|{i}|23-12-2026", interval="day",
                       start=f"2019-01-0{i}", end=f"2019-01-0{i}",
                       status="ready" if i < 5 else "unavailable",
                       reason=None if i < 5 else "expired_expiries_not_discovered",
                       coverage_scope=None if i < 5 else "expiry_discovery",
                       fixture=i)

    def fetch(self, task):
        i=task["fixture"]
        self.calls.append(i)
        if self.fatal:
            raise ProviderError("authentication")
        if not self.replay and i<4 or self.reject:
            raise ProviderError("invalid_daily_timestamp",fatal=False)
        if i in (3,4):
            return []
        if not self.replay:
            return []
        return [dict(timestamp=task["start"]+"T09:15:00+05:30",
                     open=1.,high=2.,low=1.,close=2.,volume=8,oi=None)]


class TestReplay(unittest.TestCase):
    def setUp(self):
        self.store=Memory()
        for segment in v1.SEGMENTS[:2]:
            state=dict(schema=1,segment=segment,start=v1.START.isoformat(),end="2019-01-04",
                       universe_path=f"{v1.ROOT}/{segment}/universe.json",universe_hash="a"*64,
                       universe_count=0,completed_plans=[],symbol_index=0,page=0,task_index=0,
                       tasks=0,priced=0,existing=0,missing=0,rows=0,gap_windows=0,
                       status="complete_with_gaps")
            self.store.write_json(v1.state_path(segment),state)
        base=batch.run_segment(self.store,Provider(),repair.SEGMENT,max_tasks=5,today=date(2019,1,5))
        self.base=copy.deepcopy(self.store.data)
        self.patches=patch.multiple(repair,BASE_TASKS=5,BASE_BATCHES=1,REJECTS=3,
                                   BASE_HASH=v1.stable(base),BASE_TIP=base["batch_tip"],
                                   BASE_UNIVERSE=base["universe_hash"],BASE_PLAN=base["generation"])
        self.patches.start()
        self.addCleanup(self.patches.stop)
    def check_base(self):
        for p,bytes_ in self.base.items():
            self.assertEqual(self.store.data[p],bytes_)
    def test_repair_resume_no_duplicate(self):
        p=Provider(True)
        st=repair.run(self.store,p,max_tasks=2)
        self.assertEqual((st["status"],st["priced"],st["rows"],st["offset"]),("in_progress",2,2,2))
        st=repair.run(self.store,p)
        self.assertEqual((st["status"],st["priced"],st["missing"],st["rows"],st["original_tasks"]),
                         ("verified",2,1,2,5))
        self.assertEqual(p.calls,[1,2,3])
        self.assertEqual(repair.verify(self.store),st)
        self.assertEqual(repair.require_recovery(self.store),st)
        self.assertEqual(repair.run(self.store,p),st)
        self.assertEqual(p.calls,[1,2,3])
        self.check_base()
    def test_store_conflict_leaves_cursor_absent(self):
        p=Provider(True);self.store.fail=True
        with self.assertRaises(v1.StoreError): repair.run(self.store,p)
        self.assertIsNone(self.store.read_json(repair.CURSOR))
        self.check_base()
    def test_gate_and_marker(self):
        with self.assertRaises(v1.DownloadError): repair.require_recovery(self.store)
        self.store.checked=False
        p=Provider(True)
        with self.assertRaises(v1.StoreError): repair.run(self.store,p)
        self.assertEqual(p.calls,[])
    def test_fatal_or_still_bad_timestamp_does_not_publish(self):
        for flag in ("fatal","reject"):
            p=Provider(True);setattr(p,flag,True)
            with self.assertRaises((v1.DownloadError,ProviderError)): repair.run(self.store,p)
            self.assertIsNone(self.store.read_json(repair.CURSOR))
        self.check_base()
    def test_original_tamper_blocks_before_fetch(self):
        p=Provider(True)
        path=batch.batch_path(repair.SEGMENT,0)
        m=self.store.read_json(path);m["entries"][0]["reason"]="no_observed_candles"
        self.store.write_json(path,m)
        with self.assertRaises(v1.DownloadError):repair.run(self.store,p)
        self.assertEqual(p.calls,[])
    def test_replayed_shard_corruption_blocks_gate(self):
        repair.run(self.store,Provider(True))
        m=self.store.read_json(repair.manifest_path(0))
        self.store.data[m["shards"][0]["path"]]=b"corrupt"
        with self.assertRaises(v1.DownloadError):repair.require_recovery(self.store)
    def test_recovery_cursor_counter_tamper_blocks(self):
        repair.run(self.store,Provider(True))
        m=self.store.read_json(repair.CURSOR);m["rows"]+=1
        self.store.write_json(repair.CURSOR,m)
        with self.assertRaises(v1.DownloadError):repair.verify(self.store)
    def test_cli_routes_and_no_market_provider_for_verify(self):
        env={"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"workflow_dispatch",
             "GITHUB_REF":"refs/heads/main","GITHUB_REPOSITORY":"Raktechx/Raking-Trading-Dashboard",
             "UPSTOX_ANALYTICS_TOKEN":"fake"}
        with patch.dict(os.environ,env,clear=True), patch(
                "raking.backtest_batch_store.BatchStore",return_value=self.store), patch(
                "raking.backtest_download.Provider",return_value=Provider(True)) as ctor, patch("builtins.print"):
            self.assertEqual(v1.main(["index_options"]),1)
            ctor.assert_not_called()
            self.assertEqual(v1.main([repair.MODE]),0)
            ctor.assert_called_once()
            ctor.reset_mock()
            self.assertEqual(v1.main([repair.MODE,"--verify-only"]),0)
            ctor.assert_not_called()
            self.assertEqual(v1.main([repair.MODE,"--verify-only","--offset","1"]),1)
            ctor.assert_not_called()

    def test_checkpoint_advanced_after_repair(self):
        repair.run(self.store,Provider(True))
        # Ordinary capture can now finalize the five original tasks.
        final=batch.run_segment(self.store,Provider(),repair.SEGMENT)
        self.assertEqual(final["tasks"],5)
        # At exact same count the changed checkpoint must not be accepted by
        # this pinned migration; a real continuation has tasks>BASE_TASKS.
        with self.assertRaises(v1.DownloadError):repair.verify(self.store)


if __name__=="__main__": unittest.main()
