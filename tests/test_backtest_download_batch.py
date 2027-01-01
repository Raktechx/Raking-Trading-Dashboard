import json
from datetime import date
from hashlib import sha256

import pytest

from raking import backtest_download as v1
from raking import backtest_download_batch as d
from raking.backtest_download_provider import ProviderError


class MemoryBatch:
    def __init__(self):
        self.data={}
        self.check=True
        self.commits=0
        self.fail=False

    def require_marker(self, *, same_run=False):
        assert same_run
        if not self.check:
            raise v1.StoreError("fixture marker missing")

    def read_bytes(self,path):
        return self.data.get(path)

    def read_json(self,path):
        data=self.read_bytes(path)
        return json.loads(data) if data is not None else None

    def write_json(self,path,obj,*,immutable=False):
        prior=self.read_json(path)
        if immutable and prior is not None and prior!=obj:
            raise v1.StoreError("immutable fixture")
        self.data[path]=json.dumps(obj,sort_keys=True).encode()

    def commit_batch(self,files,*,cursor_path,expected_cursor):
        if self.fail and len(files)>1:
            raise v1.StoreError("simulated private ref conflict")
        assert self.read_json(cursor_path)==expected_cursor
        for path,data in files.items():
            if path!=cursor_path and path in self.data:
                assert self.data[path]==data
        self.data.update(files)
        if len(files)>1:
            self.commits+=1
        return {"commit_sha":"a"*40,"files":{p:{"sha256":sha256(v).hexdigest(),"bytes":len(v)} for p,v in files.items()}}


class FakeProvider:
    def __init__(self):
        self.calls=0
        self.discovers=0

    def universe(self,segment):
        self.discovers+=1
        return [{"symbol":"FIXTURE"}]

    def list_tasks(self,segment,start,end,*,universe=None):
        for i in range(1,6):
            yield dict(segment=segment,start=f"2019-01-0{i}",end=f"2019-01-0{i}",
                       interval="day",status="ready",symbol=universe[0]["symbol"],
                       strike=i)

    def fetch(self,task):
        self.calls+=1
        if task["strike"]==2:
            return []
        return [dict(timestamp=task["start"]+"T00:00:00+05:30",open=1,high=2,low=1,close=2,volume=8,oi=None)]


def setup_prior(store):
    for segment in v1.SEGMENTS[:2]:
        state=dict(schema=1,segment=segment,start=v1.START.isoformat(),end="2019-01-04",
                   universe_path=f"{v1.ROOT}/{segment}/universe.json",universe_hash="a"*64,
                   universe_count=0,completed_plans=[],symbol_index=0,page=0,task_index=0,
                   tasks=0,priced=0,existing=0,missing=0,rows=0,gap_windows=0,
                   status="complete_with_gaps")
        store.write_json(v1.state_path(segment),state)


def test_batch_order_and_marker_before_provider():
    s,p=MemoryBatch(),FakeProvider()
    with pytest.raises(v1.DownloadError,match="previous"):
        d.run_segment(s,p,"index_options")
    s.check=False
    with pytest.raises(v1.StoreError):
        d.run_segment(s,p,"index_options")
    assert p.calls==p.discovers==0


def test_batch_resume_and_integrity():
    s,p=MemoryBatch(),FakeProvider();setup_prior(s)
    partial=d.run_segment(s,p,"index_options",max_tasks=2,today=date(2019,1,5))
    assert partial["tasks"]==2 and partial["priced"]==1 and partial["missing"]==1
    assert partial["batch_count"]==1 and s.commits==1
    assert d.verify_segment(s,"index_options")["verified_tasks"]==2
    final=d.run_segment(s,p,"index_options",today=date(2019,1,8))
    assert final["status"]=="complete_with_gaps"
    assert final["end"]=="2019-01-05" and final["rows"]==4 and final["batch_count"]==2
    assert p.discovers==1 and p.calls==5 and s.commits==2
    assert d.verify_segment(s,"index_options")["verified_rows"]==4
    assert d.verify_segment(s,"index_options",offset=1)["verified_tasks"]==3
    assert d.run_segment(s,p,"index_options")==final
    assert p.calls==5


def test_atomic_failure_does_not_advance():
    s,p=MemoryBatch(),FakeProvider();setup_prior(s);s.fail=True
    with pytest.raises(v1.StoreError,match="conflict"):
        d.run_segment(s,p,"index_options",today=date(2019,1,5))
    checkpoint=s.read_json(v1.state_path("index_options"))
    assert checkpoint["tasks"]==0 and checkpoint["batch_count"]==0 and s.commits==0
    s.fail=False
    assert d.run_segment(s,p,"index_options")["rows"]==4


def test_tampered_data_and_chain_rejected():
    s,p=MemoryBatch(),FakeProvider();setup_prior(s)
    d.run_segment(s,p,"index_options",today=date(2019,1,5))
    m=s.read_json(d.batch_path("index_options",0));shard=m["shards"][0]["path"]
    stored=s.data[shard];s.data[shard]=b"not gzip"
    with pytest.raises(v1.DownloadError,match="checksum"):
        d.verify_segment(s,"index_options")
    s.data[shard]=stored
    m["previous_hash"]="b"*64;s.write_json(d.batch_path("index_options",0),m)
    with pytest.raises(v1.DownloadError,match="manifest"):
        d.verify_segment(s,"index_options")


def test_fatal_provider_failure_aborts_batch_without_commit():
    s,p=MemoryBatch(),FakeProvider();setup_prior(s)
    old=p.fetch
    def fail_second(task):
        if task["strike"]==2:
            raise ProviderError("fixture auth")
        return old(task)
    p.fetch=fail_second
    with pytest.raises(ProviderError):
        d.run_segment(s,p,"index_options",today=date(2019,1,5))
    checkpoint=s.read_json(v1.state_path("index_options"))
    assert checkpoint["tasks"]==0 and s.commits==0


def test_discovery_gap_not_invented_candle_sessions():
    p=FakeProvider()
    task=dict(segment="commodities",start="2019-01-01",end="2026-12-26",status="unavailable",
              coverage_scope="expiry_discovery",reason="unsupported",interval="day")
    result,rows=d.observe(p,task)
    assert result["weekday_without_candle_count"]==0 and rows==[] and p.calls==0


class CountingBatch(MemoryBatch):
    def __init__(self):
        super().__init__()
        self.page_reads=0
        self.cursor_only_commits=0

    def read_json(self,path):
        if "/plans/" in path and path.endswith(".json"):
            self.page_reads+=1
        return super().read_json(path)

    def commit_batch(self,files,*,cursor_path,expected_cursor):
        result=super().commit_batch(files,cursor_path=cursor_path,expected_cursor=expected_cursor)
        if len(files)==1:
            self.cursor_only_commits+=1
        return result


class LargeProvider(FakeProvider):
    def list_tasks(self,segment,start,end,*,universe=None):
        for i in range(650):
            yield dict(segment=segment,start="2019-01-01",end="2019-01-01",
                       interval="day",status="ready",symbol=universe[0]["symbol"],strike=i)


def test_page_cache_and_atomic_boundary_preserve_checkpoint_and_audit():
    s,p=CountingBatch(),LargeProvider()
    setup_prior(s)
    # Write-once discovery compares prior pages; exclude those six/seven reads
    # by setting up the plan with a single first-task run.
    first=d.run_segment(s,p,"index_options",max_tasks=1,today=date(2019,1,5))
    assert first["task_index"]==1 and p.calls==1
    before_reads,before_cursors=s.page_reads,s.cursor_only_commits
    state=d.run_segment(s,p,"index_options",max_tasks=599)
    assert state["tasks"]==600 and state["page"]==6 and state["task_index"]==0
    assert s.page_reads-before_reads==6
    assert s.cursor_only_commits==before_cursors
    assert state["priced"]==599 and state["rows"]==599 and state["missing"]==1
    assert p.calls==600
    final=d.run_segment(s,p,"index_options")
    assert final["status"]=="complete_with_gaps" and final["tasks"]==650
    assert final["rows"]==649 and p.calls==650
    offset,total=0,0
    while offset is not None:
        result=d.verify_segment(s,"index_options",offset)
        total+=result["verified_rows"]
        offset=result["next_offset"]
    assert total==649


def test_legacy_boundary_cursor_resumes_without_repeat():
    s,p=MemoryBatch(),LargeProvider()
    setup_prior(s)
    state=d.run_segment(s,p,"index_options",max_tasks=100,today=date(2019,1,5))
    assert state["page"]==1 and state["task_index"]==0
    # Old implementation persisted page 0, index 100 until its next iteration.
    state.update(page=0,task_index=100)
    s.write_json(v1.state_path("index_options"),state)
    next_state=d.run_segment(s,p,"index_options",max_tasks=25)
    assert next_state["tasks"]==125 and next_state["page"]==1 and next_state["task_index"]==25
    assert p.calls==125


def test_boundary_commit_failure_preserves_old_cursor():
    s,p=MemoryBatch(),LargeProvider()
    setup_prior(s)
    before=d.run_segment(s,p,"index_options",max_tasks=75,today=date(2019,1,5))
    assert before["page"]==0 and before["task_index"]==75
    s.fail=True
    with pytest.raises(v1.StoreError,match="conflict"):
        d.run_segment(s,p,"index_options",max_tasks=25)
    assert s.read_json(v1.state_path("index_options"))==before
    s.fail=False
    completed=d.run_segment(s,p,"index_options",max_tasks=25)
    assert completed["tasks"]==100 and completed["page"]==1 and completed["task_index"]==0
    assert d.verify_segment(s,"index_options")["verified_tasks"]==100



def _paused_fixture(store, monkeypatch):
    import hashlib
    setup_prior(store)
    index = dict(schema=2, segment="index_options", start=v1.START.isoformat(),
                 end="2024-12-31", universe_path=f"{v1.ROOT}/index_options/universe.json",
                 universe_hash="b"*64, universe_count=3, symbol_index=2,
                 completed_plans=[
                     dict(prefix=f"{v1.ROOT}/index_options/plans/{i:05d}-fixture",
                          pages=1, tasks=1) for i in range(2)
                 ], page=51, task_index=25, tasks=43369, priced=28857,
                 existing=0, missing=14512, rows=796735, gap_windows=43369,
                 status="in_progress", batch_count=1743, batch_tip="c"*64)
    ip = d.state_path("index_options")
    op = f"{v1.ROOT}/index_options/recovery-expired-day-v1/manifest.json"
    store.write_json(ip, index)
    store.write_json(op, {"fixture": "frozen overlay", "status": "verified"})
    def pin(path):
        raw = store.read_bytes(path)
        return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw,
                            usedforsecurity=False).hexdigest()
    monkeypatch.setattr(d, "PAUSED_INDEX_BLOB", pin(ip))
    monkeypatch.setattr(d, "PAUSED_INDEX_OVERLAY", pin(op))
    return ip, op


def test_paused_index_rejects_old_prefix_even_with_matching_blob(monkeypatch):
    import hashlib
    s,p=MemoryBatch(),FakeProvider()
    ip,_=_paused_fixture(s,monkeypatch)
    previous=s.read_json(ip)
    previous.update(tasks=42769, missing=13912, gap_windows=42769,
                    batch_count=1719, page=45)
    s.write_json(ip,previous)
    raw=s.read_bytes(ip)
    monkeypatch.setattr(d,"PAUSED_INDEX_BLOB",
                        hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw,
                                     usedforsecurity=False).hexdigest())
    before=dict(s.data)
    with pytest.raises(v1.DownloadError,match="paused index checkpoint mismatch"):
        d.run_segment(s,p,"stock_options",paused_index=True)
    assert p.discovers==p.calls==0 and s.data==before


def test_paused_index_explicit_stock_mode_preserves_prefix_and_resume(monkeypatch):
    s,p=MemoryBatch(),FakeProvider()
    ip,op=_paused_fixture(s,monkeypatch)
    before=dict(s.data)
    with pytest.raises(v1.DownloadError,match="previous"):
        d.run_segment(s,p,"stock_options")
    assert p.discovers==p.calls==0
    part=d.run_segment(s,p,"stock_options",paused_index=True,max_tasks=2,today=date(2019,1,5))
    assert part["segment"]=="stock_options" and part["tasks"]==2
    assert part["status"]=="in_progress"
    final=d.run_segment(s,p,"stock_options",paused_index=True)
    assert final["status"]=="complete_with_gaps" and final["rows"]==4
    assert p.discovers==1 and p.calls==5
    assert all(s.data[k]==v for k,v in before.items())
    assert all(k.startswith(f"{v1.ROOT}/stock_options/") for k in s.data.keys()-before.keys())
    assert s.read_bytes(ip)==before[ip] and s.read_bytes(op)==before[op]
    assert d.verify_segment(s,"stock_options")["verified_rows"]==4
    with pytest.raises(v1.DownloadError,match="previous"):
        d.run_segment(s,p,"futures")
    with pytest.raises(v1.DownloadError,match="invalid paused"):
        d.run_segment(s,p,"futures",paused_index=True)


@pytest.mark.parametrize("change", ["base","overlay","missing_base","missing_overlay","prior","marker"])
def test_paused_index_fails_before_provider_or_write(monkeypatch,change):
    s,p=MemoryBatch(),FakeProvider()
    ip,op=_paused_fixture(s,monkeypatch)
    if change=="base":
        s.data[ip]+=b" "
    elif change=="overlay":
        s.data[op]+=b" "
    elif change=="missing_base":
        del s.data[ip]
    elif change=="missing_overlay":
        del s.data[op]
    elif change=="prior":
        del s.data[v1.state_path("index_spot")]
    else:
        s.check=False
    before=dict(s.data)
    with pytest.raises((v1.DownloadError,v1.StoreError)):
        d.run_segment(s,p,"stock_options",paused_index=True)
    assert p.discovers==p.calls==0 and s.data==before


def test_paused_index_pin_drift_after_capture_not_reported_success(monkeypatch):
    s,p=MemoryBatch(),FakeProvider()
    ip,op=_paused_fixture(s,monkeypatch)
    old=p.fetch
    def mutate_after_response(task):
        rows=old(task)
        s.data[op]+=b" "
        return rows
    p.fetch=mutate_after_response
    with pytest.raises(v1.DownloadError,match="paused index checkpoint mismatch"):
        d.run_segment(s,p,"stock_options",paused_index=True,max_tasks=1)
    assert s.read_json(d.state_path("stock_options"))["tasks"]==0
    assert s.read_bytes(ip)
    with pytest.raises(v1.DownloadError,match="paused index checkpoint mismatch"):
        d.run_segment(s,p,"stock_options",paused_index=True)



def test_paused_index_cli_routes_only_stock_options(monkeypatch,capsys):
    from raking import backtest_batch_store
    s,p=MemoryBatch(),FakeProvider()
    ip,op=_paused_fixture(s,monkeypatch)
    before={ip:s.data[ip],op:s.data[op]}
    for key,val in {"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"workflow_dispatch",
                    "GITHUB_REF":"refs/heads/main","GITHUB_REPOSITORY":"Raktechx/Raking-Trading-Dashboard",
                    "UPSTOX_ANALYTICS_TOKEN":"fixture"}.items():
        monkeypatch.setenv(key,val)
    monkeypatch.setattr(backtest_batch_store,"BatchStore",lambda token:s)
    monkeypatch.setattr(v1,"Provider",lambda token:p)
    assert v1.main([d.PAUSED_INDEX_MODE,"--verify-only"])==1
    assert v1.main([d.PAUSED_INDEX_MODE,"--offset","1"])==1
    assert p.discovers==p.calls==0
    capsys.readouterr()
    assert v1.main([d.PAUSED_INDEX_MODE])==0
    result=json.loads(capsys.readouterr().out)
    assert result["segment"]=="stock_options" and result["index_options_status"]=="paused_in_progress"
    assert result["rows"]==4
    assert all(s.data[k]==v for k,v in before.items())


def _independent_fixture(monkeypatch):
    s,p=MemoryBatch(),FakeProvider()
    _paused_fixture(s,monkeypatch)
    d.run_segment(s,p,"stock_options",paused_index=True,max_tasks=1,today=date(2019,1,5))
    return s


@pytest.mark.parametrize("segment", ("futures","commodities","stocks_5minute"))
def test_independent_research_preserves_every_other_prefix_and_resumes(monkeypatch,segment):
    s,p=_independent_fixture(monkeypatch),FakeProvider()
    before=dict(s.data)
    with pytest.raises(v1.DownloadError,match="previous"):
        d.run_segment(s,p,segment)
    assert p.calls==p.discovers==0
    part=d.run_segment(s,p,segment,independent=True,max_tasks=2,today=date(2019,1,5))
    assert part["tasks"]==2 and part["status"]=="in_progress"
    final=d.run_segment(s,p,segment,independent=True)
    assert final["status"]=="complete_with_gaps" and final["rows"]==4
    assert p.discovers==1 and p.calls==5
    assert all(s.data[k]==v for k,v in before.items())
    assert all(k.startswith(f"{v1.ROOT}/{segment}/") for k in s.data.keys()-before.keys())
    assert d.verify_segment(s,segment)["verified_rows"]==4


@pytest.mark.parametrize("change", ("missing_stock","invalid_stock","missing_index",
                                    "missing_daily","bad_overlay","marker","invalid_mode"))
def test_independent_research_fails_closed_before_provider(monkeypatch,change):
    s,p=_independent_fixture(monkeypatch),FakeProvider()
    target="futures"
    if change=="missing_stock":
        del s.data[d.state_path("stock_options")]
    elif change=="invalid_stock":
        s.data[d.state_path("stock_options")]=b"{}"
    elif change=="missing_index":
        del s.data[d.state_path("index_options")]
    elif change=="missing_daily":
        del s.data[d.state_path("stocks_daily")]
    elif change=="bad_overlay":
        s.data[f"{v1.ROOT}/index_options/recovery-expired-day-v1/manifest.json"]+=b" "
    elif change=="marker":
        s.check=False
    else:
        target="index_options"
    before=dict(s.data)
    with pytest.raises((v1.DownloadError,v1.StoreError)):
        d.run_segment(s,p,target,independent=True)
    assert p.calls==p.discovers==0 and s.data==before


def test_independent_research_detects_non_target_drift_before_batch(monkeypatch):
    s,p=_independent_fixture(monkeypatch),FakeProvider()
    previous=s.read_bytes(d.state_path("stock_options"))
    old=p.fetch
    def drift(task):
        rows=old(task)
        s.data[d.state_path("stock_options")]=previous+b" "
        return rows
    p.fetch=drift
    with pytest.raises(v1.DownloadError,match="independent checkpoint changed"):
        d.run_segment(s,p,"futures",independent=True,max_tasks=1,today=date(2019,1,5))
    assert s.read_json(d.state_path("futures"))["tasks"]==0


@pytest.mark.parametrize("mode,target", tuple(v1.INDEPENDENT_RESEARCH_MODES.items()))
def test_independent_cli_routes_only_one_segment(monkeypatch,capsys,mode,target):
    from raking import backtest_batch_store
    s,p=_independent_fixture(monkeypatch),FakeProvider()
    before=dict(s.data)
    for key,val in {"GITHUB_ACTIONS":"true","GITHUB_EVENT_NAME":"workflow_dispatch",
                    "GITHUB_REF":"refs/heads/main","GITHUB_REPOSITORY":"Raktechx/Raking-Trading-Dashboard",
                    "UPSTOX_ANALYTICS_TOKEN":"fixture"}.items():
        monkeypatch.setenv(key,val)
    monkeypatch.setattr(backtest_batch_store,"BatchStore",lambda token:s)
    monkeypatch.setattr(v1,"Provider",lambda token:p)
    assert v1.main([mode,"--verify-only"])==1
    assert v1.main([mode,"--offset","1"])==1
    assert p.discovers==p.calls==0
    capsys.readouterr()
    assert v1.main([mode])==0
    result=json.loads(capsys.readouterr().out)
    assert result["segment"]==target and result["capture_mode"]=="independent_research"
    assert all(s.data[k]==v for k,v in before.items())
    assert all(k.startswith(f"{v1.ROOT}/{target}/") for k in s.data.keys()-before.keys())


def test_independent_futures_stops_before_index_and_keeps_cursor(monkeypatch):
    class StockThenIndex(FakeProvider):
        def universe(self,segment):
            self.discovers+=1
            return [{"symbol":"STOCK","kind":"equity"},{"symbol":"INDEX","kind":"index"}]
    s,p=_independent_fixture(monkeypatch),StockThenIndex()
    state=d.run_segment(s,p,"futures",independent=True,today=date(2019,1,5))
    assert p.calls==5 and state["tasks"]==5 and state["symbol_index"]==1
    assert state["status"]=="in_progress"
    before=dict(s.data)
    assert d.run_segment(s,p,"futures",independent=True)==state
    assert p.calls==5 and s.data==before
