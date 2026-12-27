import copy
from datetime import date
from hashlib import sha256

import pytest

from raking import backtest_download as d


class MemoryStore:
    def __init__(self, marker=True):
        self.marker = marker
        self.values = {}
        self.shards = {}
        self.writes = 0

    def require_marker(self, *, same_run=False):
        if not self.marker:
            raise d.StoreError("fixture marker missing")

    def read_json(self, path):
        return copy.deepcopy(self.values.get(path))

    def write_json(self, path, value, *, immutable=False):
        prior = self.values.get(path)
        if immutable and prior is not None and prior != value:
            raise d.StoreError("immutable fixture")
        self.values[path] = copy.deepcopy(value)

    def write_shard(self, path, rows, fields):
        assert tuple(fields) == d.FIELDS
        self.writes += 1
        self.shards[path] = dict(rows=len(rows), sha256=sha256(repr(rows).encode()).hexdigest(),
                                first_date=rows[0]["timestamp"][:10],
                                last_date=rows[-1]["timestamp"][:10], bytes=1)
        return self.shards[path].copy()

    def verify_shard(self, path, expected):
        return self.shards.get(path) == {k: v for k, v in expected.items() if k != "path"}


class FakeProvider:
    calls = 0
    discovers = 0

    def universe(self, segment):
        self.discovers += 1
        return [{"symbol": "FIXTURE"}]

    def list_tasks(self, segment, start, end, *, universe=None):
        assert start == d.START
        for day in ("2019-01-01", "2019-01-02"):
            yield dict(segment=segment, start=day, end=day, status="ready", interval="day",
                       symbol=universe[0]["symbol"], contract="FIXTURE", key="NSE_EQ|FIXTURE")

    def fetch(self, task):
        self.calls += 1
        return [dict(timestamp=task["start"]+"T09:15:00+05:30", open=1,
                     high=2, low=1, close=2, volume=7, oi=None)]


def test_safe_marker_and_order_before_provider():
    p = FakeProvider()
    with pytest.raises(d.StoreError):
        d.run_segment(MemoryStore(False), p, "stocks_daily")
    with pytest.raises(d.DownloadError, match="previous segment"):
        d.run_segment(MemoryStore(), p, "index_spot")
    assert p.discovers == p.calls == 0


def test_resumable_exact_task_and_readback():
    store, p = MemoryStore(), FakeProvider()
    s = d.run_segment(store, p, "stocks_daily", max_tasks=1, today=date(2019, 1, 3))
    assert s["tasks"] == 1 and s["status"] == "in_progress"
    assert s["observed_first"] == "2019-01-01"
    s = d.run_segment(store, p, "stocks_daily", today=date(2019, 1, 9))
    assert s["status"] == "complete" and s["end"] == "2019-01-03"
    assert s["rows"] == s["priced"] == 2 and p.calls == 2
    assert p.discovers == 1
    assert d.run_segment(store, p, "stocks_daily") == s
    assert p.calls == 2


def test_replay_after_interrupted_checkpoint_checks_shard():
    p, store = FakeProvider(), MemoryStore()
    task = next(p.list_tasks("stocks_daily", d.START, d.START, universe=[{"symbol":"FIXTURE"}]))
    r = d.capture_task(store, p, task)
    assert d.capture_task(store, p, task) == r
    assert p.calls == store.writes == 1
    store.shards.clear()
    with pytest.raises(d.DownloadError, match="shard"):
        d.capture_task(store, p, task)


def test_unavailable_and_gap_manifest_never_imputes():
    p, store = FakeProvider(), MemoryStore()
    task = dict(segment="index_spot", start="2019-01-01", end="2019-01-03",
                status="unavailable", reason="provider_floor", interval="5minute")
    r = d.capture_task(store, p, task)
    assert r["status"] == "unavailable" and r["rows"] == 0
    assert r["first_date"] is r["last_date"] is None
    assert len(r["weekday_without_candle"]) == 3 and not r["shards"]
    assert p.calls == store.writes == 0


def test_no_live_access_from_public_pr_or_local(monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setenv("GITHUB_REPOSITORY", "Raktechx/Raking-Trading-Dashboard")
    assert d.main(["check"]) == 1 and capsys.readouterr().out == "FAIL\n"


def test_public_summary_is_aggregate_only():
    store, p = MemoryStore(), FakeProvider()
    s = d.public_summary(d.run_segment(store, p, "stocks_daily"))
    assert "universe" not in s and "generation" not in s and s["rows"] == 2


def test_invalid_candle_order_and_outside_date():
    task = {"start":"2019-01-01", "end":"2019-01-01", "interval":"5minute"}
    for rows in ([{"timestamp":"2019-01-01T09:15:00"}],
                 [{"timestamp":"2019-01-02T09:15:00+05:30"}],
                 [{"timestamp":"2019-01-01T09:20:00+05:30"},{"timestamp":"2019-01-01T09:15:00+05:30"}]):
        with pytest.raises(d.DownloadError):
            d.gap_summary(task, rows)


def test_existing_archive_marker_not_re_downloaded():
    p, store = FakeProvider(), MemoryStore()
    task = dict(segment="stocks_daily", start="2019-01-01", end="2019-01-03",
                status="existing", reason="existing_archive", interval="day")
    r = d.capture_task(store, p, task)
    assert r["status"] == "existing" and r["rows"] == 0
    assert not r["weekday_without_candle"] and p.calls == store.writes == 0


def test_private_manifest_verification_complete_and_partial():
    store, p = MemoryStore(), FakeProvider()
    d.run_segment(store, p, "stocks_daily", max_tasks=1, today=date(2019, 1, 3))
    result = d.verify_segment(store, "stocks_daily")
    assert result["verified_tasks"] == result["verified_rows"] == 1
    d.run_segment(store, p, "stocks_daily")
    result = d.verify_segment(store, "stocks_daily", offset=1)
    assert result["verified_tasks"] == result["verified_rows"] == 1
    store.shards.clear()
    with pytest.raises(d.DownloadError, match="shard"):
        d.verify_segment(store, "stocks_daily")



@pytest.mark.parametrize("altered", [
    {"rows": 3},
    {"priced": 1, "existing": 1},
    {"gap_windows": 2},
    {"observed_last": "2019-01-03"},
    {"status": "complete_with_gaps"},
])
def test_final_audit_reconciles_aggregate(altered):
    s, p = MemoryStore(), FakeProvider()
    state = d.run_segment(s, p, "stocks_daily", today=date(2019, 1, 3))
    s.values[d.state_path("stocks_daily")] = dict(state, **altered)
    with pytest.raises(d.DownloadError, match="audit aggregate"):
        d.verify_segment(s, "stocks_daily")
    assert p.calls == 2


def test_verified_slices_bind_same_manifest_and_reconcile(monkeypatch):
    s, p = MemoryStore(), FakeProvider()
    state = d.run_segment(s, p, "stocks_daily", today=date(2019, 1, 3))
    monkeypatch.setattr(d, "MAX_TASKS", 1)
    left = d.verify_segment(s, "stocks_daily", offset=0)
    right = d.verify_segment(s, "stocks_daily", offset=1)
    assert left["manifest_sha256"] == right["manifest_sha256"] == d.stable(state)
    assert left["next_offset"] == 1 and right["next_offset"] is None
    totals = d.reconcile_v1_verification_slices([left, right])
    assert totals["status"] == "verified_manifest_metadata"
    assert totals["tasks"] == totals["priced"] == totals["rows"] == 2
    assert totals["observed_first"] == "2019-01-01"
    assert totals["observed_last"] == "2019-01-02"
    for wrong in ([left], [right, left], [left, left], [left, right, right]):
        with pytest.raises(d.DownloadError):
            d.reconcile_v1_verification_slices(wrong)
    changed = copy.deepcopy(right)
    changed["manifest_sha256"] = "0" * 64
    with pytest.raises(d.DownloadError, match="slice mismatch"):
        d.reconcile_v1_verification_slices([left, changed])
    changed = copy.deepcopy(right)
    changed["verified_summary"]["priced"] = 0
    changed["verified_summary"]["existing"] = 1
    changed["verified_summary"]["rows"] = 0
    changed["verified_rows"] = 0
    changed["verified_summary"]["observed_first"] = None
    changed["verified_summary"]["observed_last"] = None
    with pytest.raises(d.DownloadError, match="aggregate mismatch"):
        d.reconcile_v1_verification_slices([left, changed])
    assert p.calls == 2


def test_audit_result_dates_must_match_verified_shards():
    s, p = MemoryStore(), FakeProvider()
    d.run_segment(s, p, "stocks_daily", today=date(2019, 1, 3))
    record = next(path for path in s.values if "/records/" in path)
    s.values[record]["first_date"] = "2019-01-02"
    with pytest.raises(d.DownloadError, match="audit date|audit record date"):
        d.verify_segment(s, "stocks_daily")


def test_audit_rejects_duplicate_task_within_slice():
    s, p = MemoryStore(), FakeProvider()
    d.run_segment(s, p, "stocks_daily", today=date(2019, 1, 3))
    page_path = next(path for path in s.values if "/plans/" in path)
    tasks = s.values[page_path]["tasks"]
    tasks[1] = copy.deepcopy(tasks[0])
    with pytest.raises(d.DownloadError, match="duplicate audit task"):
        d.verify_segment(s, "stocks_daily")


def test_audit_rejects_checkpoint_change_during_read():
    class ChangedStore(MemoryStore):
        reads = 0
        armed = False

        def read_json(self, path):
            data = super().read_json(path)
            if self.armed and path == d.state_path("stocks_daily"):
                self.reads += 1
                if self.reads > 1:
                    data["rows"] += 1
            return data

    s, p = ChangedStore(), FakeProvider()
    d.run_segment(s, p, "stocks_daily", today=date(2019, 1, 3))
    s.armed = True
    with pytest.raises(d.DownloadError, match="audit manifest changed"):
        d.verify_segment(s, "stocks_daily")


def test_partial_audit_not_final_reconciliation():
    s, p = MemoryStore(), FakeProvider()
    d.run_segment(s, p, "stocks_daily", max_tasks=1, today=date(2019, 1, 3))
    partial = d.verify_segment(s, "stocks_daily")
    assert partial["verified_summary"]["rows"] == 1
    with pytest.raises(d.DownloadError, match="requires final"):
        d.reconcile_v1_verification_slices([partial])


def test_final_audit_mixed_existing_gap_and_priced_records():
    class Mixed(FakeProvider):
        def list_tasks(self, segment, start, end, *, universe=None):
            base = next(super().list_tasks(segment, start, end, universe=universe))
            yield dict(base, status="existing", reason="archive_bounds")
            yield dict(base, start="2019-01-02", end="2019-01-02",
                       status="unavailable", reason="provider_floor")
            yield dict(base, start="2019-01-03", end="2019-01-04")

    s, p = MemoryStore(), Mixed()
    state = d.run_segment(s, p, "stocks_daily", today=date(2019, 1, 4))
    before = copy.deepcopy(s.values)
    result = d.verify_segment(s, "stocks_daily")
    totals = d.reconcile_v1_verification_slices([result])
    assert state["status"] == "complete_with_gaps"
    assert totals["tasks"] == 3 and totals["rows"] == totals["priced"] == 1
    assert totals["existing"] == totals["missing"] == 1
    assert totals["gap_windows"] == 2
    assert p.calls == 1 and s.values == before
    # Output is only aggregate metadata, not record identities or market rows.
    import json
    encoded = json.dumps(result)
    assert "FIXTURE" not in encoded and "candles/" not in encoded
