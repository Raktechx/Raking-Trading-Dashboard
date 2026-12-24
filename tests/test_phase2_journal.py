from datetime import datetime
from pathlib import Path
import shutil
import subprocess

import pytest

from raking.phase2_journal import _chart, _mistakes, build_journal
from raking.staging_snapshot import build_staging_snapshot

NOW = datetime.fromisoformat("2026-12-24T06:30:00+00:00")


def test_empty_journal(tmp_path):
    journal = build_journal(build_staging_snapshot({}, generated_at=NOW), tmp_path, now=NOW)
    assert journal["trades"] == []
    assert all(r["count"] == r["evaluable"] == 0 for r in journal["mistakes"])
    assert journal["review"]["requested_day"] is None


def test_mistakes_are_version_and_cohort_scoped():
    row = dict(group="INDEX", cohort="unblocked-recorded", rules_version="2026-12-21a",
               grade="B", status="CLOSED", entry_day="2026-12-21", exit_day="2026-12-21", exit_time="15:16")
    assert _mistakes(row) == (["wrong_grade", "late_exit"], ["wrong_grade", "late_exit"])
    for change in (dict(rules_version=None), dict(cohort="blocked-counterfactual"), dict(group="SWING")):
        assert _mistakes({**row, **change}) == ([], [])
    assert _mistakes({**row, "grade": "A", "exit_time": "15:15"})[0] == []


def test_chart_projection_rejects_bad_data_and_future():
    chart = dict(bar_close=["2026-12-24 10:00"], open=[100], high=[101], low=[99], close=[100])
    assert len(_chart(chart, now=NOW)) == 1
    for patch in (dict(high=[90]), dict(low=[True]), dict(bar_close=["2026-12-24 15:25"]), dict(close=[])):
        assert _chart({**chart, **patch}, now=NOW) == []


def test_actual_journal_preserves_rows_and_no_assumed_mfe():
    from raking.staging_snapshot import read_staging_snapshot
    root = Path(__file__).parents[1]
    snapshot = read_staging_snapshot(root / "docs/next/staging_snapshot.json")
    journal = build_journal(snapshot, root, now=NOW)
    assert len(journal["trades"]) == len(snapshot["ledger"])
    for row in journal["trades"]:
        assert row["mfe"] == snapshot["ledger"][row["id"]]["mfe"]
        assert row["mae"] == snapshot["ledger"][row["id"]]["mae"]
        assert row["net_pnl"] == snapshot["ledger"][row["id"]]["net_pnl"]


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_browser_json_offline():
    script = Path(__file__).parents[1] / "raking/phase2_journal.js"
    js = """const assert=require('node:assert/strict'), j=require(process.argv[1]);
    const row={id:'2026-12-21|M&M|10:00',note:'<img src=x onerror=alert(1)>',tags:['trend']};
    const value={version:1,entries:[row]}, map=new Map(), storage={getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)};
    assert.deepEqual(j.load(storage),{version:1,entries:[]}); j.save(value,storage);
    assert.deepEqual(j.load(storage),value); assert.deepEqual(j.importJSON(j.exportJSON(value)),value);
    const node={}; j.renderText(node,row.note); assert.equal(node.textContent,row.note);
    for(const bad of [{...value,extra:true},{...value,entries:[row,row]},{...value,entries:[{...row,tags:['other']}]},{...value,entries:[{...row,note:'x'.repeat(2001)}]}]) assert.throws(()=>j.validate(bad));
    assert.throws(()=>j.importJSON('x'.repeat(500001)));"""
    subprocess.run(["node", "-e", js, str(script)], check=True)
