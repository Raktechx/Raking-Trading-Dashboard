"""Owner-approved stage-only desk: shared numbers, evidence and fail-closed states."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import re

import pytest
import requests

from raking.live_desk_data import build_live_model, option_mark, read_source
from raking.live_desk_html import render_live_desk
from raking.staging_snapshot import build_staging_snapshot
from raking.next_streamlit import live_document

NOW = datetime(2026, 12, 24, 5, 15, tzinfo=timezone.utc)
PHASE = {"content_sha256": "b"*64, "packages": {"journal": {"mistakes": [
    {"code": "wrong_grade", "count": 1, "evaluable": 4}]}}}
ROOT = Path(__file__).resolve().parents[1]


def fixture():
    rec = {"index": "NIFTY", "group": "INDEX", "side": "CE", "day": "2026-12-24",
           "signal_time": "10:20", "result": "OPEN", "expiry": "2026-12-31", "opt_entry": 100,
           "opt_sl": 90, "opt_tp": 140, "option": "NIFTY 26000 CE", "strike": 26000,
           "lot_size": 65, "grade": "A", "score": 82, "ltp": 110, "ltp_time": "10:44",
           "sent_tg": True, "opt_key": "never-publish-this"}
    options = {"a": dict(rec,id="a"), "b": dict(rec,id="b",blocked=True,block_reason="range filter"),
               "c": dict(rec,id="c",sent_tg=False), "d": dict(rec,id="d",sent_tg=True,tg_state="pending"),
               "e": dict(rec,id="e",result="TP",opt_exit=120,exit_time="10:40"),
               "f": dict(rec,id="f",result="SL",opt_exit=90,exit_time="10:40",blocked=True)}
    swing = {"last_bar":"2026-12-24", "open":[{"sym":"ABC","signal":"2026-12-23","entry_date":"2026-12-24","entry":100,"sl":90,"tp":130,"last":105,"days":0,"qty":10}],"pending":[],"closed":[]}
    health = {"market_closed":False,"cycle_finished_at":NOW.isoformat(),"last_scan_at":NOW.isoformat(),
              "components":{"scan":"ok"},"sources":{k:{"status":"ok","last_recorded_check":NOW.isoformat()} for k in ("NIFTY","BANKNIFTY","SENSEX","STOCKS")}}
    checks = {"checked_at":NOW.isoformat(),"observed_at":NOW.isoformat(),"indexes":{
        "NIFTY":{"bar_time_ist":"10:40","sides":{"CE":[{"name":"ATM long build-up","met":True,"measured_atr":None,"threshold_atr":None},
                                                        {"name":"Put writing","met":False,"measured_atr":None,"threshold_atr":None}],"PE":[]}},
        "BANKNIFTY":None,"SENSEX":None}}
    def snap():
        return build_staging_snapshot(options,swing,generated_at=NOW,source_observed_at=NOW,health=health,index_checks=checks)
    return options,swing,health,snap


def test_open_active_mark_delivery_and_today():
    options,swing,health,snap=fixture()
    model=build_live_model(snap(),options,swing,PHASE,now=NOW)
    assert model["market"]=="open" and model["fresh"]
    assert len(model["active"])==1
    assert len(model["open"])==4
    a=model["active"][0]
    assert (a["entry"],a["stop"],a["target"],a["mark"],a["points"],a["minutes"]) == (100,90,140,110,10,24)
    assert a["net"] is not None and 0<a["net"]<650
    assert model["today"]["closed"]==1 and model["today"]["wins"]==1 and model["today"]["losses"]==0
    assert model["today"]["net"]==model["reports"][1]["net_pnl"] or model["today"]["net"] in {r["net_pnl"] for r in model["reports"] if r["cohort"]=="unblocked-recorded"}
    assert model["near"][0]["met"]==1 and model["near"][0]["known"]==2 and model["near"][0]["missing"]==["Put writing"]
    sw=[r for r in model["open"] if r["group"]=="SWING"][0]
    assert sw["net"] is None and sw["mark"]==105 and sw["holding_days"]==0
    assert model["today_state"]=="current"
    assert "+5 pts · +5%" in render_live_desk(model)
    html=render_live_desk(model)
    assert "alert sent to Telegram" in html and "never-publish-this" not in html
    assert "CLOSE TO A SIGNAL" in html and 'data-check-at=' in html and "Put writing" in html
    assert "default-src &#x27;none&#x27;" in html and "connect-src &#x27;none&#x27;" in html
    assert json.loads(re.search(r'id="live-desk-data">(.+?)</script>',html).group(1))==model


def test_stale_closed_and_missing_mark():
    options,swing,health,snap=fixture()
    stale=build_live_model(snap(),options,swing,PHASE,now=NOW+timedelta(minutes=4))
    assert stale["market"]=="open" and not stale["fresh"]
    assert stale["today_state"]=="unavailable"
    assert all(value is None for value in stale["today"].values())
    assert stale["reports"] == build_live_model(snap(),options,swing,PHASE,now=NOW)["reports"]
    health["market_closed"]=True
    closed=build_live_model(snap(),options,swing,PHASE,now=NOW)
    assert closed["market"]=="closed" and not closed["fresh"]
    assert closed["today_state"]=="closed-observed" and closed["today"]["wins"]==1
    future=build_live_model(snap(),options,swing,PHASE,now=NOW+timedelta(days=1))
    assert future["market"]=="unknown" and future["today"]["net"] is None
    row=snap()["ledger"]["a"]
    for patch in ({"ltp":None},{"ltp_time":"bad"},{"ltp_time":"10:00"},{"ltp_time":"11:00"},{"lot_size":1},{"opt_entry":None}):
        assert option_mark(dict(options["a"],**patch),row,NOW)["mark"] is None
    wrong=dict(options["a"],expiry="invalid")
    assert option_mark(wrong,row,NOW)["net"] is None


def test_empty_and_input_safety(tmp_path):
    snapshot=build_staging_snapshot({},generated_at=NOW)
    model=build_live_model(snapshot,{}, {},PHASE,now=NOW)
    assert model["market"]=="unknown" and not model["open"] and model["today"]["net"] is None
    assert all(r["met"] is None for r in model["near"])
    html=render_live_desk(model)
    assert 'Signal status unavailable.' in html and "No recorded data available" in html
    assert read_source(tmp_path/"absent")=={}
    p=tmp_path/"raw.json";p.write_text("[]");assert read_source(p)=={}
    p.write_text("bad");assert read_source(p)=={}
    p.write_text('{"safe":1}');assert read_source(p)=={"safe":1}
    with pytest.raises(ValueError):build_live_model(snapshot,{}, {},PHASE,now=NOW.replace(tzinfo=None))


def test_exact_streamlit_static_document_and_mismatch(tmp_path):
    from streamlit.testing.v1 import AppTest
    folder=ROOT/"docs/next"
    document=(folder/"live-desk.html").read_text(encoding="utf-8")
    assert live_document(folder/"staging_snapshot.json")==document
    app=AppTest.from_file(str(ROOT/"pages/next.py"),default_timeout=30).run()
    assert not app.exception
    docs=[item.proto.srcdoc for item in app.get("iframe") if item.proto.srcdoc and "id=\"live-desk-data\"" in item.proto.srcdoc]
    assert docs==[document]
    for name in ("staging_snapshot.json","phase2_snapshot.json"):
        (tmp_path/name).write_bytes((folder/name).read_bytes())
    file=tmp_path/"live-desk.html"
    with pytest.raises(ValueError):live_document(tmp_path/"staging_snapshot.json")
    file.write_text(document.replace('"stage_sha":"','"stage_sha":"wrong'))
    with pytest.raises(ValueError):live_document(tmp_path/"staging_snapshot.json")


def test_offline_network_guard():
    with pytest.raises(requests.ConnectionError, match="Offline tests prohibit external HTTP"):
        requests.get("https://example.invalid/")


def test_prior_scan_current_publication_is_not_session_zero():
    options,swing,health,_=fixture()
    next_day=NOW+timedelta(days=1)
    health.update(market_closed=True,cycle_finished_at=next_day.isoformat())
    health["sources"]={k:{"status":"market_closed","last_recorded_check":next_day.isoformat()} for k in health["sources"]}
    snap=build_staging_snapshot(options,swing,generated_at=next_day,source_observed_at=next_day,health=health)
    model=build_live_model(snap,options,swing,PHASE,now=next_day)
    assert model["market"]=="closed" and model["today_state"]=="no-session-evidence"
    assert all(value is None for value in model["today"].values())
    assert model["reports"]==snap["reconciliation"]
    assert 'id="today-metrics" hidden' in render_live_desk(model)


def test_evidenced_same_day_closed_zero_remains_zero():
    _,_,health,_=fixture()
    health.update(market_closed=True)
    snap=build_staging_snapshot({},generated_at=NOW,source_observed_at=NOW,health=health)
    model=build_live_model(snap,{}, {},PHASE,now=NOW)
    assert model["today_state"]=="closed-observed"
    assert model["today"]["net"]==0 and model["today"]["trades"]==0
    assert model["today"]["wins"]==0 and model["today"]["losses"]==0
