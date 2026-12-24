import csv
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from raking.next_dashboard_data import build_view, load_view, SECTIONS
from raking.staging_snapshot import build_staging_snapshot, write_staging_snapshot

NOW = datetime(2026, 12, 24, 8, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]


def fixture():
    rec = {"index": "NIFTY", "group": "INDEX", "side": "CE", "day": "2026-12-24",
           "signal_time": "09:35", "exit_time": "10:00", "result": "TP", "expiry": "2026-12-31",
           "opt_entry": 100, "opt_exit": 120, "opt_sl": 90, "lot_size": 65,
           "grade": "A", "score": 82, "opt_key": "never-publish-this"}
    return build_staging_snapshot({"a": dict(rec, id="a"), "b": dict(rec, id="b", blocked=True)},
                                  generated_at=NOW, source_observed_at=NOW)


def check(view):
    assert [s["id"] for s in view["sections"]] == [s[0] for s in SECTIONS]
    for s in view["sections"]:
        for table in s["tables"]:
            assert all(len(row) == len(table["columns"]) for row in table["rows"])
            assert all(type(cell) in (str, float, int, type(None)) for row in table["rows"] for cell in row)
    json.dumps(view, allow_nan=False)
    return {s["id"]: s for s in view["sections"]}


def test_view_reconciles_separate_cohorts_and_uses_strict_snapshot(tmp_path):
    snap = fixture()
    original = deepcopy(snap)
    view = build_view(snap, now=NOW)
    sections = check(view)
    assert snap == original
    assert view["meta"]["freshness"] == "current"
    assert "never-publish-this" not in json.dumps(view)
    totals = sections["paper"]["tables"][0]["rows"]
    assert len(totals) == 2
    assert {row[1] for row in totals} == {"unblocked-recorded", "blocked-counterfactual"}
    assert {row[-1] for row in totals} == {row["net_pnl"] for row in snap["reconciliation"]}
    path = tmp_path / "staging_snapshot.json"
    write_staging_snapshot(path, snap)
    assert load_view(path, now=NOW) == view
    assert load_view(path, now=NOW + timedelta(minutes=16))["meta"]["freshness"] == "stale"
    snap["ledger"]["a"]["net_pnl"] = 1
    invalid = build_view(snap, now=NOW)
    assert invalid["meta"]["status"] == "unavailable"
    assert not check(invalid)["paper"]["tables"]


def test_empty_missing_future_and_unknown(tmp_path):
    for v in (load_view(tmp_path / "no.json", now=NOW), build_view(fixture(), now=NOW - timedelta(seconds=1))):
        assert v["meta"]["status"] == "unavailable"
        check(v)
    snap = build_staging_snapshot({}, generated_at=NOW)
    v = build_view(snap, now=NOW)
    assert v["meta"]["freshness"] == "unknown"
    assert check(v)["paper"]["tables"][1]["rows"] == []


def test_real_research_and_source_counts():
    options = json.loads((ROOT / "data/signals.json").read_text())
    swing = json.loads((ROOT / "data/pullback_signals.json").read_text())
    snap = build_staging_snapshot(options, swing, generated_at=NOW)
    view = build_view(snap, now=NOW, research_dir=ROOT / "docs/research")
    tabs = check(view)
    assert len(tabs["signals"]["tables"][0]["rows"]) == snap["counts"]["signals"]
    assert len(tabs["paper"]["tables"][1]["rows"]) == snap["counts"]["signals"]
    for f, tab in zip(("weekly-options.csv", "weekly-swing.csv"), tabs["research"]["tables"]):
        with (ROOT / "docs/research" / f).open() as handle:
            assert len(tab["rows"]) == len(list(csv.DictReader(handle)))


def test_research_invalid_or_secret_text_not_rendered(tmp_path):
    path = tmp_path / "master-options.csv"
    with (ROOT / "docs/research/master-options.csv").open() as handle:
        reader = csv.DictReader(handle)
        row = next(reader)
        row["filter"] = "owner@example.test"
        with path.open("w") as out:
            writer = csv.DictWriter(out, reader.fieldnames)
            writer.writeheader()
            writer.writerow(row)
    view = build_view(fixture(), now=NOW, research_dir=tmp_path)
    assert "owner@example.test" not in json.dumps(view)
    assert not check(view)["research"]["tables"]



def test_quiet_archive_is_allowed_aggregate_only():
    view = build_view(fixture(), now=NOW, research_dir=ROOT / "docs/research")
    table = next(t for t in check(view)["research"]["tables"] if t["title"].startswith("Index quiet-day"))
    assert len(table["rows"]) == 36
    assert any(r[0] == "train" and r[1] == "NIFTY" and r[2] == "OR15" and r[3] == 0.43 for r in table["rows"])
    assert all(r[4] == 0 and r[7] is None for r in table["rows"] if r[0] == "heldout")
