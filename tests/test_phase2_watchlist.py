from datetime import datetime, timedelta
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from raking.phase2_watchlist import build_watchlist
from raking.staging_snapshot import build_staging_snapshot

NOW = datetime.fromisoformat("2026-12-24T07:00:00+00:00")


def test_index_checks_require_recorded_bar_and_timestamp(tmp_path):
    path = tmp_path / "data/live_state.json"
    path.parent.mkdir()
    raw = {"updated": "2026-12-24 12:28:00", "checked_at": "2026-12-24 12:29:00",
           "checks": {"NIFTY": {"time": "12:25", "price": 100, "vwap": 95, "ema20": 98,
                                 "ema50": True, "vol_x": 1.5, "CE": {"ATM long build-up": True, "secret": True}}},
           "charts": {"NIFTY": {"bar_close": ["2026-12-24 12:25"]}}}
    path.write_text(json.dumps(raw))
    snapshot = build_staging_snapshot({}, generated_at=NOW)
    result = build_watchlist(snapshot, tmp_path, now=NOW)
    nifty = next(r for r in result["symbols"] if r["symbol"] == "NIFTY")
    assert nifty["indicators"]["price"] == 100
    assert nifty["indicators"]["ema50"] is None
    assert nifty["availability"]["price"] == "current"
    assert nifty["observed_at"] == "2026-12-24T06:55:00+00:00"
    assert len(nifty["conditions"]) == 1
    assert "secret" not in json.dumps(result)
    stale = build_watchlist(snapshot, tmp_path, now=NOW+timedelta(minutes=20))
    assert next(r for r in stale["symbols"] if r["symbol"]=="NIFTY")["availability"]["price"] == "stale"
    raw["charts"]["NIFTY"]["bar_close"] = ["2026-12-23 12:25"]
    path.write_text(json.dumps(raw))
    unmatched = build_watchlist(snapshot, tmp_path, now=NOW)
    assert next(r for r in unmatched["symbols"] if r["symbol"]=="NIFTY")["indicators"]["price"] is None


def test_missing_corrupt_sources_unavailable(tmp_path):
    snapshot = build_staging_snapshot({}, generated_at=NOW)
    watch = build_watchlist(snapshot, tmp_path, now=NOW)
    assert len(watch["symbols"]) == 3
    assert all(all(v is None for v in row["indicators"].values()) for row in watch["symbols"])


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_browser_rule_validation_and_freshness():
    script = Path(__file__).parents[1] / "raking/phase2_watchlist.js"
    js = """const assert=require('node:assert/strict'),w=require(process.argv[1]);
    const r={symbol:'NIFTY',indicator:'price',operator:'>',threshold:99};
    const o={symbol:'NIFTY',indicators:{price:100},availability:{price:'current'},observed_at:'2026-12-24T06:55:00+00:00'};
    const now=Date.parse('2026-12-24T07:00:00Z');
    assert.equal(w.evaluate(r,o,now).status,'matched');
    assert.equal(w.evaluate({...r,threshold:101},o,now).status,'not_matched');
    assert.equal(w.evaluate(r,o,now+1000000).status,'unavailable');
    assert.equal(w.evaluate(r,o,now-1000000).status,'unavailable');
    assert.equal(w.evaluate(r,{...o,availability:{price:'historical'}},now).status,'unavailable');
    assert.equal(w.evaluate(r,{...o,observed_at:'2026-12-24T06:55:00'},now).status,'unavailable');
    for(const r2 of [{...r,threshold:Infinity},{...r,operator:'eval'},{...r,indicator:'__proto__'},{...r,extra:1}]) assert.throws(()=>w.validateRule(r2));
    const d={version:1,symbols:['NIFTY'],rules:[r]}, map=new Map(), storage={getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)};
    w.save(d,storage); assert.deepEqual(w.load(storage),d); assert.deepEqual(w.importJSON(w.exportJSON(d)),d);
    assert.throws(()=>w.importJSON('x'.repeat(100001)));
    assert.throws(()=>w.validate({...d,symbols:[]}));
    const node={};w.renderText(node,'<script>');assert.equal(node.textContent,'<script>');"""
    subprocess.run(["node", "-e", js, str(script)], check=True)
