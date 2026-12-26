"""Exercise original v1 data and cursor through the atomic Git transaction model."""
from __future__ import annotations

import base64
from datetime import date

import pytest

from raking import backtest_download as legacy
from raking import backtest_download_v1_batch as buffered
from raking import backtest_private_store as private
from raking.backtest_batch_store import BatchStore
from test_backtest_batch_store import GitAPI, Reply


class MixedAPI(GitAPI):
    """Supports both legacy Contents writes and real atomic Git Data writes."""
    def __init__(self):
        super().__init__()
        self.puts = 0

    def request(self, method, url, **kw):
        suffix = url[len(private.BASE):]
        if not suffix.startswith("/contents/") or suffix == "/contents/" + private.MARKER:
            return super().request(method, url, **kw)
        assert kw["allow_redirects"] is False
        assert kw["headers"]["Authorization"] == "Bearer fixture"
        assert self.calls[-1] == ("GET", "")
        assert self.last_metadata_private
        self.calls.append((method, suffix))
        path = suffix.removeprefix("/contents/")
        old = self.current_files().get(path)
        if method == "GET":
            assert kw["params"] == {"ref": "main"}
            if old is None:
                return Reply(404)
            return Reply(200, dict(path=path, type="file", encoding="base64",
                                   size=len(old), sha=private._git_blob_sha(old),
                                   content=base64.b64encode(old).decode()))
        assert method == "PUT"
        self.puts += 1
        body = kw["json"]
        assert body["branch"] == "main"
        assert body.get("sha") == (private._git_blob_sha(old) if old is not None else None)
        self.commit_external(path, base64.b64decode(body["content"], validate=True))
        return Reply(200, {})


@pytest.fixture(autouse=True)
def actions(monkeypatch):
    for key,val in {"GITHUB_ACTIONS":"true", "GITHUB_EVENT_NAME":"workflow_dispatch",
                    "GITHUB_REF":"refs/heads/main", "GITHUB_REPOSITORY":"Raktechx/Raking-Trading-Dashboard",
                    "GITHUB_RUN_ID":"123", "GITHUB_RUN_ATTEMPT":"1"}.items():
        monkeypatch.setenv(key,val)
    monkeypatch.setattr(private.time, "sleep", lambda _: None)


class Provider:
    def __init__(self, count=12):
        self.count = count
        self.calls = 0

    def universe(self, segment):
        return [{"symbol": f"FIXTURE{i}"} for i in range(self.count)]

    def list_tasks(self, segment, start, end, *, universe):
        for i in range(1, 4):
            yield dict(segment=segment, symbol=universe[0]["symbol"],
                       start=f"2019-01-0{i}", end=f"2019-01-0{i}", interval="day",
                       status="existing" if i == 2 else "ready")

    def fetch(self, task):
        self.calls += 1
        if task["symbol"] == "FIXTURE0" and task["start"] == "2019-01-03":
            return []
        return [dict(timestamp=task["start"] + "T09:15:00+05:30", open=1,
                     high=3, low=1, close=2, volume=8, oi=None)]


def client(api, cls=BatchStore):
    return cls("fixture", session=api)


def records(api):
    return {p: b for p,b in api.current_files().items()
            if "/records/" in p or "/candles/" in p}


def test_v1_atomic_capture_exact_legacy_records_and_lower_io():
    slow_api, fast_api = MixedAPI(), MixedAPI()
    slow, fast = client(slow_api, private.PrivateStore), client(fast_api)
    sp, fp = Provider(), Provider()
    a = legacy.run_segment(slow, sp, "stocks_daily", today=date(2019,1,3))
    b = buffered.run_segment(fast, fp, "stocks_daily", today=date(2019,1,3))
    stats = ["schema", "status", "start", "end", "universe_hash", "symbol_index",
             "tasks", "priced", "missing", "existing", "rows", "gap_windows",
             "observed_first", "observed_last"]
    assert {k:a[k] for k in stats} == {k:b[k] for k in stats}
    assert records(slow_api) == records(fast_api)
    assert sp.calls == fp.calls == 24
    assert fast_api.puts == 0 and fast_api.patch_count < slow_api.puts / 10
    assert len(fast_api.calls) < len(slow_api.calls) / 2
    print(f"legacy_requests={len(slow_api.calls)} legacy_commits={slow_api.puts} "
          f"atomic_requests={len(fast_api.calls)} atomic_commits={fast_api.patch_count}")
    assert legacy.verify_segment(fast, "stocks_daily")["verified_tasks"] == 36


def test_resume_original_cursor_and_existing_bytes():
    api = MixedAPI()
    p = Provider(4)
    old = client(api, private.PrivateStore)
    first = legacy.run_segment(old,p,"stocks_daily",max_tasks=5,today=date(2019,1,3))
    before = records(api)
    assert first["tasks"] == 5 and first["schema"] == 1
    final = buffered.run_segment(client(api),p,"stocks_daily",today=date(2020,1,1))
    assert final["status"] == "complete_with_gaps" and final["end"] == "2019-01-03"
    assert final["tasks"] == 12 and p.calls == 8
    assert {x:records(api)[x] for x in before} == before
    verified = legacy.verify_segment(client(api, private.PrivateStore),"stocks_daily")
    assert verified["verified_tasks"] == 12 and verified["verified_rows"] == 7


def test_failed_batch_preserves_existing_cursor_and_files():
    api=MixedAPI(); p=Provider(4)
    legacy.run_segment(client(api,private.PrivateStore),p,"stocks_daily",
                       max_tasks=4,today=date(2019,1,3))
    before=api.current_files()
    api.patch_status=403
    with pytest.raises(private.StoreError):
        buffered.run_segment(client(api),p,"stocks_daily")
    assert api.current_files() == before
    api.patch_status=200
    final=buffered.run_segment(client(api),p,"stocks_daily")
    assert final["tasks"] == 12 and final["rows"] == 7


def test_ambiguous_commit_reloads_persisted_cursor():
    api=MixedAPI(); p=Provider(4)
    legacy.run_segment(client(api,private.PrivateStore),p,"stocks_daily",
                       max_tasks=3,today=date(2019,1,3))
    api.patch_timeout=True
    with pytest.raises(private.StoreError):
        buffered.run_segment(client(api),p,"stocks_daily")
    api.patch_timeout=False
    reader=client(api)
    reader.require_marker(same_run=True)
    prior=reader.read_json(legacy.state_path("stocks_daily"))
    assert prior["tasks"] > 3
    before=p.calls
    final=buffered.run_segment(client(api),p,"stocks_daily")
    assert final["tasks"] == 12
    assert p.calls-before <= 8
    assert legacy.verify_segment(client(api),"stocks_daily")["verified_rows"] == 7


def test_v1_index_spot_order_and_legacy_verification():
    api=MixedAPI(); p=Provider(2)
    with pytest.raises(legacy.DownloadError, match="previous"):
        buffered.run_segment(client(api),p,"index_spot")
    assert p.calls == 0
    buffered.run_segment(client(api),p,"stocks_daily",today=date(2019,1,3))
    final=buffered.run_segment(client(api),p,"index_spot",today=date(2019,1,3))
    assert final["schema"] == 1 and final["tasks"] == 6
    assert legacy.verify_segment(client(api),"index_spot")["verified_tasks"] == 6


def test_fatal_provider_failure_does_not_publish_partial_task():
    api=MixedAPI(); p=Provider(4)
    legacy.run_segment(client(api,private.PrivateStore),p,"stocks_daily",
                       max_tasks=3,today=date(2019,1,3))
    before=api.current_files()
    from raking.backtest_download_provider import ProviderError
    def fail(_task):
        raise ProviderError("fixture provider failure")
    p.fetch=fail
    with pytest.raises(ProviderError):
        buffered.run_segment(client(api),p,"stocks_daily")
    assert api.current_files()==before


def test_capture_cap_increased_but_audit_slice_stays_bounded():
    api=MixedAPI(); p=Provider(40)
    final=buffered.run_segment(client(api),p,"stocks_daily",today=date(2019,1,3))
    assert final["tasks"] == 120
    a=legacy.verify_segment(client(api),"stocks_daily")
    b=legacy.verify_segment(client(api),"stocks_daily",offset=a["next_offset"])
    assert a["verified_tasks"] == 100 and a["next_offset"] == 100
    assert b["verified_tasks"] == 20 and b["next_offset"] is None
    with pytest.raises(legacy.DownloadError):
        buffered.run_segment(client(api),p,"stocks_daily",max_tasks=601)


def test_private_buffer_never_overwrites_immutable_or_exceeds_bounds(monkeypatch):
    api=MixedAPI()
    old=client(api,private.PrivateStore)
    legacy.run_segment(old,Provider(2),"stocks_daily",max_tasks=3,today=date(2019,1,3))
    before=api.current_files()
    adapter=buffered.BufferedV1Store(client(api),"stocks_daily")
    path=legacy.state_path("stocks_daily").rsplit("/",1)[0]+"/records/test.json"
    adapter.write_json(path,{"first":1},immutable=True)
    with pytest.raises(private.StoreError,match="differs"):
        adapter.write_json(path,{"second":2},immutable=True)
    with pytest.raises(private.StoreError,match="invalid"):
        adapter.write_json("backtest-data/v1/index_spot/test.json",{},immutable=True)
    monkeypatch.setattr(buffered,"MAX_FILES",1)
    with pytest.raises(private.StoreError,match="bounds"):
        adapter.write_json(path+"2.json",{},immutable=True)
    assert api.current_files() == before


class BudgetAPI(MixedAPI):
    remaining = 5000
    low_after_patch = False

    def request(self, method, url, **kw):
        response = super().request(method, url, **kw)
        if self.low_after_patch and method == "PATCH":
            self.remaining = buffered.API_RESERVE - 1
        response.headers = {"X-RateLimit-Remaining": str(self.remaining),
                            "X-RateLimit-Resource": "core"}
        return response


def test_low_budget_before_capture_makes_no_provider_request_or_commit():
    api, p = BudgetAPI(), Provider(4)
    api.remaining = buffered.API_RESERVE - 1
    with pytest.raises(private.StoreError) as error:
        buffered.run_segment(client(api), p, "stocks_daily", today=date(2019,1,3))
    assert private.check_diagnostic(error.value) == "private storage API budget low; retry after cooldown"
    assert p.calls == api.patch_count == 0
    assert legacy.state_path("stocks_daily") not in api.current_files()


def test_low_budget_after_atomic_commit_stops_then_resumes_exactly():
    api, p = BudgetAPI(), Provider(12)
    api.low_after_patch = True
    with pytest.raises(private.StoreError) as error:
        buffered.run_segment(client(api), p, "stocks_daily", today=date(2019,1,3))
    assert private.check_diagnostic(error.value) == "private storage API budget low; retry after cooldown"
    assert api.patch_count == 1
    initial = client(api)
    initial.require_marker(same_run=True)
    saved = initial.read_json(legacy.state_path("stocks_daily"))
    assert 0 < saved["tasks"] < 36
    assert legacy.verify_segment(initial, "stocks_daily")["verified_tasks"] == saved["tasks"]
    original = records(api)
    old_calls = p.calls
    # New dispatch sees refreshed quota and re-reads the actual cursor.
    api.low_after_patch = False
    api.remaining = 5000
    result = buffered.run_segment(client(api), p, "stocks_daily")
    assert result["tasks"] == 36 and p.calls == 24
    assert p.calls - old_calls < 24
    assert {k: records(api)[k] for k in original} == original
