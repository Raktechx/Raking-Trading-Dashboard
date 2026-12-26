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
