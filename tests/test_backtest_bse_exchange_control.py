import json
from datetime import date
from unittest.mock import patch

import pytest

from raking import backtest_bse_exchange_control as c
from raking import backtest_bse_rejected_diagnostic as diag
from raking.backtest_download_provider import ProviderError
from test_backtest_bse_rejected_diagnostic import FakeStore, OfflineProvider, row, blob


def test_exact_two_pairs_selected_from_pinned_fixture():
    s=FakeStore()
    a,b=s.patches()
    with a,b,patch.object(c,"PINS",tuple(s.pins)),patch.object(c,"CONTROL_DATE",date(2024,10,1)):
        pairs=c.select_pairs(s)
        assert len(pairs)==2 and {x[0] for x in pairs}=={"CE","PE"}
        assert all(p[1]["start"]=="2024-09-04" and p[2]["start"]=="2019-01-01" for p in pairs)
        # Drift in one of the full-population pinned plan pages is rejected.
        s.files[f"{diag.PLAN_PREFIX}/{s.pins[-1][4]:05d}.json"]["tasks"][0]={"drift":True}
        with pytest.raises(ValueError):
            c.select_pairs(s)


@pytest.fixture
def control_fixture(monkeypatch):
    s=FakeStore()
    OfflineProvider.calls, OfflineProvider.replies=[],[]
    monkeypatch.setattr(diag,"BASE_BLOB",blob(s.state))
    monkeypatch.setattr(diag,"PINS",tuple(s.pins))
    monkeypatch.setattr(c,"BASE_BLOB",blob(s.state))
    monkeypatch.setattr(c,"PINS",tuple(s.pins))
    monkeypatch.setattr(c,"CONTROL_DATE",date(2024,10,1))
    monkeypatch.setattr(c,"require_frozen_index",lambda store:None)
    values=(c.digest([123456.7]*4),c.digest([987654]),c.digest([555555]))
    monkeypatch.setattr(c,"CONTROL",{"CE":values,"PE":values})
    return s


def control_rows():
    return [row("2024-10-01T09:15:00+05:30"),row("2024-09-30T09:15:00+05:30")]


def test_four_calls_only_matched_control_and_overlap(control_fixture):
    small=control_rows()
    long=small+[row("2024-09-03T09:15:00+05:30")]
    OfflineProvider.replies=[small,long,small,long]
    result=c.run_control(control_fixture,OfflineProvider,"PRIVATE_TOKEN")
    assert result["logical_gets"]==4 and result["sampled_ohlc_and_overlap_gate_pass"]
    assert len(set(OfflineProvider.calls))==4
    assert all(x["original_only_before_tail"]==1 and x["matched_dates"]==2
               and x["tail"]["ohlc_equal"] and x["tail"]["volume_equal"] and x["tail"]["oi_equal"]
               for x in result["pairs"])
    for forbidden in ("123456.7","987654","555555","PRIVATE_TOKEN","BSE_FO","2024-10-01"):
        assert forbidden not in json.dumps(result)


@pytest.mark.parametrize("k",["empty","price","long_missing","duplicate","mixed","range","volume"])
def test_adverse_conditions_not_overclaimed(control_fixture,k):
    small=control_rows()
    whole=control_rows()
    if k=="empty":
        small=[]
    elif k=="price":
        small[0]=row("2024-10-01T09:15:00+05:30",12)
    elif k=="long_missing":
        whole=whole[:1]
    elif k=="duplicate":
        whole.append(whole[0])
    elif k=="mixed":
        whole[0]=row("2024-10-01T00:00:00+05:30")
    elif k=="range":
        whole=ProviderError("provider_date_range_rejected",fatal=False)
    else:
        small[0]=small[0][:5]+[1,555555]
    OfflineProvider.replies=[small,whole,control_rows(),control_rows()]
    result=c.run_control(control_fixture,OfflineProvider,"PRIVATE_TOKEN")
    assert result["logical_gets"]==4 and not result["sampled_ohlc_and_overlap_gate_pass"]


def test_volume_and_oi_are_reported_separately(control_fixture):
    rows=control_rows()
    rows[0]=rows[0][:5]+[1,None]
    OfflineProvider.replies=[rows,rows,control_rows(),control_rows()]
    result=c.run_control(control_fixture,OfflineProvider,"PRIVATE_TOKEN")
    assert result["sampled_ohlc_and_overlap_gate_pass"]
    assert result["pairs"][0]["tail"]["volume_equal"] is False
    assert result["pairs"][0]["tail"]["oi_equal"] is None


def test_frozen_guard_before_provider_and_after(control_fixture,monkeypatch):
    def fail(store):
        raise ValueError("frozen checkpoint mismatch")
    monkeypatch.setattr(c,"require_frozen_index",fail)
    with pytest.raises(ValueError):
        c.run_control(control_fixture,OfflineProvider,"PRIVATE_TOKEN")
    assert OfflineProvider.calls==[]


def test_rate_limit_stops_before_additional_requests(control_fixture):
    OfflineProvider.replies=[ProviderError("upstox_rate_limited",retryable=True)]
    with pytest.raises(ProviderError):
        c.run_control(control_fixture,OfflineProvider,"PRIVATE_TOKEN")
    assert len(OfflineProvider.calls)==1



def test_frozen_drift_after_four_calls_rejects_result(control_fixture,monkeypatch):
    n=0
    def guard(store):
        nonlocal n
        n+=1
        if n==2:
            raise ValueError("checkpoint drift")
    monkeypatch.setattr(c,"require_frozen_index",guard)
    OfflineProvider.replies=[control_rows() for _ in range(4)]
    with pytest.raises(ValueError,match="checkpoint drift"):
        c.run_control(control_fixture,OfflineProvider,"PRIVATE_TOKEN")
    assert len(OfflineProvider.calls)==4


def test_no_expiry_date_is_not_exchange_match(control_fixture):
    rows=[row("2024-09-30T09:15:00+05:30")]
    OfflineProvider.replies=[rows,rows,control_rows(),control_rows()]
    result=c.run_control(control_fixture,OfflineProvider,"PRIVATE_TOKEN")
    assert result["pairs"][0]["tail"]["control_date_present"] is False
    assert not result["sampled_ohlc_and_overlap_gate_pass"]



def test_new_mode_routes_only_to_diagnostic():
    from pathlib import Path
    w=(Path(__file__).resolve().parents[1]/".github/workflows/private-backtest-download.yml").read_text()
    assert w.count("inputs.segment != 'diagnose_bse_exchange_control'")==2
    assert "inputs.segment == 'diagnose_bse_exchange_control' || inputs.segment == 'diagnose_bse_rejected_windows' || inputs.segment == 'diagnose_index_clock_conflicts') && !inputs.verify_only && inputs.verify_offset == 0" in w
    assert "diagnose_bse_exchange_control) python -m raking.backtest_bse_exchange_control ;;" in w
    assert "group: private-backtest-data" in w and "cancel-in-progress: false" in w
