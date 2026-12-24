from datetime import datetime, timedelta, timezone
import csv
import gzip
import json

import pytest

from raking.phase2_shadow import (
    HOURS, build_shadow_studies, classify_prior_sessions, option_cells,
    regime_archive, swing_exit_cells, weekly_shadow_section,
)

NOW = datetime(2026,12,24,8,tzinfo=timezone.utc)


def test_prior_regime_boundaries_and_missing():
    assert classify_prior_sessions([])["regime"] == "unavailable"
    assert classify_prior_sessions([(101,99,100)]*15)["regime"] == "range"
    up = [(101+i*2,99+i*2,100+i*2) for i in range(15)]
    assert classify_prior_sessions(up)["regime"] == "trend_up"
    assert classify_prior_sessions(list(reversed(up)))["regime"] == "trend_down"
    wide = [(101,99,100)]*10 + [(110,90,100)]*5
    assert classify_prior_sessions(wide)["regime"] == "high_volatility"
    assert classify_prior_sessions([(100,100,100)]*15)["regime"] == "unavailable"
    assert classify_prior_sessions([(100,101,100)]*15)["regime"] == "unavailable"


def make_archive(path, *, duplicate=False, altered=False):
    day = datetime(2026,10,29)
    observed = 0
    with gzip.open(path,"wt",encoding="utf8",newline="") as f:
        w=csv.writer(f)
        w.writerow(("ts","name","open","high","low","close"))
        while observed<17:
            if day.weekday()<5:
                x = 100 + (30 if altered and observed==15 else observed)
                for hm in HOURS:
                    row=(f"{day:%Y-%m-%d} {hm}", "NIFTY",x,x+1,x-1,x)
                    w.writerow(row)
                    if duplicate and observed==5 and hm==HOURS[0]:
                        w.writerow(row)
                observed+=1
            day+=timedelta(days=1)


def test_archive_no_lookahead_incomplete_prior_and_calendar_gaps(tmp_path):
    p=tmp_path/"a.gz"; make_archive(p)
    rows=regime_archive(p,now=NOW)
    known=[r for r in rows if r["regime"]!="unavailable"]
    assert len(known)==2 and all(r["prior_as_of"] < r["day"] for r in known)
    make_archive(p,altered=True)
    altered=regime_archive(p,now=NOW)
    assert next(r for r in altered if r["day"]==known[0]["day"]) == known[0]
    make_archive(p,duplicate=True)
    assert all(r["regime"]=="unavailable" for r in regime_archive(p,now=NOW))
    assert regime_archive(tmp_path/"none",now=NOW)==[]


def record(day="2026-11-16", group="STOCK", **kwargs):
    return dict(day=day,index="ABC" if group=="STOCK" else "NIFTY",group=group,expiry=day,
                side="CE",result="TP",signal_time="10:00",exit_time="11:00",lot_size=65,
                opt_entry=100,opt_sl=70,opt_exit=150,volume_x=1.5,atm_oi_pct=-3,**kwargs)


def test_options_fixed_splits_and_cohorts_keep_missing_spread_explicit():
    rows=[record(),record("2026-12-11",blocked=True),record(group="INDEX"),
          record(group="STOCK",opt_bid_at_signal=100,opt_ask_at_signal=103)]
    cells=option_cells(rows,[])
    assert {r["split"] for r in cells}=={"train","heldout"}
    assert {r["cohort"] for r in cells}=={"unblocked-recorded","blocked-counterfactual"}
    assert {r["slippage_pct_per_side"] for r in cells}=={0,.5,1}
    assert {r["bucket"] for r in cells if r["dimension"]=="premium_spread_2pct"}=={"unavailable","at_or_above"}
    assert {r["bucket"] for r in cells if r["dimension"]=="atm_oi_change_5"}=={"below"}
    assert all(r["ci_low"] is None and r["decision"]=="research_only_no_promotion" for r in cells)
    assert any(r["dimension"]=="expiry" and r["bucket"]=="expiry_day" for r in cells)


def test_option_modeled_cost_slippage_and_ci():
    rows=[record(f"2026-11-{16+i%5:02d}") for i in range(20)]
    cells=option_cells(rows,[])
    volume=[r for r in cells if r["dimension"]=="volume_ratio_1_5"]
    assert all(r["ci_low"] is not None and r["priced_closed"]==20 for r in volume)
    assert volume[0]["net_inr"]>volume[1]["net_inr"]>volume[2]["net_inr"]


def test_swing_proxy_and_missing_public_journal_are_not_verified_net(tmp_path):
    d=tmp_path/"docs/research"; d.mkdir(parents=True)
    p=d/"master-swing.csv"
    p.write_text("variant,split,source_as_of,slippage_pct_per_side,closed,legacy_cost_proxy_inr\n"
                 "shadow_hold5,train,2026-12-18,.5,3,20\n"
                 "untrusted,train,2026-12-18,.5,3,5\n")
    cells=swing_exit_cells(p,now=NOW)
    assert len(cells)==1 and cells[0]["verified_net_inr"] is None
    assert cells[0]["legacy_fee_proxy_inr"]==20
    source=tmp_path/"data"; source.mkdir()
    (source/"signals.json").write_text(json.dumps({"a":record(), "future":record("2026-12-25")}))
    result=build_shadow_studies({},tmp_path,now=NOW)
    assert result["prospective"]["observed_sessions"] is None
    assert result["prospective"]["priced_closed"] is None
    assert {r["split"] for r in result["option_cells"]}=={"train"}
    assert result["sources"]["signals_sha256"]
    assert "Phase 2 shadow-only research" in weekly_shadow_section(tmp_path,p,now=NOW)
    with pytest.raises(ValueError):
        build_shadow_studies({},tmp_path,now=NOW.replace(tzinfo=None))


def test_corrupt_signal_source_fails_closed(tmp_path):
    d=tmp_path/"data"; d.mkdir()
    (d/"signals.json").write_text("[]")
    with pytest.raises(ValueError):
        build_shadow_studies({},tmp_path,now=NOW)
