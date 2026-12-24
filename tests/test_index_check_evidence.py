from copy import deepcopy
from datetime import datetime, timedelta
import json

import pytest

from raking.index_check_evidence import project_index_checks, validate_index_checks
from raking.staging_snapshot import build_from_files, build_staging_snapshot, validate_staging_snapshot, StagingSnapshotError
from raking.next_dashboard_data import build_view

NOW = datetime.fromisoformat("2026-12-24T06:00:00+00:00")


def raw():
    return {"updated": "2026-12-24 11:00:00", "checked_at": "2026-12-24 11:28:00",
            "checks": {"NIFTY": {"time": "10:55", "price": 500,
                                 "CE_atm": 123, "CE": {
                                     "Trend (VWAP + EMA20/50)": True,
                                     "Range high break / pullback": False,
                                     "Wide opening range (0.42 of 0.43× ATR)": False,
                                     "secret": "not-for-export"},
                                 "PE": {"Call writing": False}}}}


def test_projection_only_fixed_recorded_fields_and_stale_poll():
    evidence = project_index_checks(raw(), generated_at=NOW)
    assert evidence["observed_at"] == "2026-12-24T05:30:00+00:00"
    assert evidence["checked_at"] == "2026-12-24T05:58:00+00:00"
    assert evidence["indexes"]["BANKNIFTY"] is None
    ce = evidence["indexes"]["NIFTY"]["sides"]["CE"]
    assert ce[-1] == {"name": "Wide opening range (ATR)", "met": False, "measured_atr": 0.42, "threshold_atr": 0.43}
    assert "secret" not in json.dumps(evidence) and "price" not in json.dumps(evidence)
    view = build_view(build_staging_snapshot({}, generated_at=NOW, index_checks=evidence), now=NOW)
    assert view["meta"]["index_checks_freshness"] == "stale"
    rows = next(t["rows"] for t in view["sections"][0]["tables"] if t["title"].startswith("Latest recorded"))
    assert ["BANKNIFTY", "CE", None, "Unknown", None, None, None, evidence["observed_at"], evidence["checked_at"]] in rows
    assert any(r[:4] == ["NIFTY", "PE", "Call writing", "Not met"] for r in rows)


@pytest.mark.parametrize("field,value", [("checked_at", "2026-12-24 12:01:00"), ("updated", "2026-12-24 11:29:00"), ("updated", "today")])
def test_invalid_dates_rejected(field, value):
    source = raw()
    source[field] = value
    with pytest.raises(ValueError):
        project_index_checks(source, generated_at=NOW)


def test_bad_bar_bool_and_duplicate_variant():
    for edit in (lambda x: x.update(time="12:00"), lambda x: x["CE"].update({"ATM long build-up": 1}),
                 lambda x: x["CE"].update({"Trend (VWAP + EMA20/50 + 15-min)": False})):
        source = raw()
        edit(source["checks"]["NIFTY"])
        with pytest.raises(ValueError):
            project_index_checks(source, generated_at=NOW)


def test_validation_rejects_injected_field_and_bad_checksum():
    evidence = project_index_checks(raw(), generated_at=NOW)
    bad = deepcopy(evidence)
    bad["indexes"]["SENSEX"] = {"token": "bad"}
    with pytest.raises(ValueError):
        validate_index_checks(bad, generated_at=NOW)
    snapshot = build_staging_snapshot({}, generated_at=NOW, index_checks=evidence)
    snapshot["index_checks"]["indexes"]["NIFTY"]["sides"]["CE"][0]["met"] = False
    with pytest.raises(StagingSnapshotError):
        validate_staging_snapshot(snapshot)


def test_corrupt_optional_input_keeps_ledger_and_unknown(tmp_path):
    options = tmp_path / "signals.json"
    options.write_text("{}")
    path = tmp_path / "live_state.json"
    for text in ("not JSON", json.dumps({"checks":{"NIFTY":{}}})):
        path.write_text(text)
        snapshot = build_from_files(options, generated_at=NOW, index_checks_path=path)
        assert snapshot["index_checks"] is None
        assert snapshot["ledger"] == {}
        view = build_view(snapshot, now=NOW)
        rows = next(t["rows"] for t in view["sections"][0]["tables"] if t["title"].startswith("Latest recorded"))
        assert len(rows) == 6 and all(r[3] == "Unknown" for r in rows)


def test_freshness_retained_then_expires():
    source = raw()
    source["updated"] = source["checked_at"]
    evidence = project_index_checks(source, generated_at=NOW)
    snapshot = build_staging_snapshot({}, generated_at=NOW, index_checks=evidence)
    assert build_view(snapshot, now=NOW)["meta"]["index_checks_freshness"] == "current"
    assert build_view(snapshot, now=NOW + timedelta(minutes=16))["meta"]["index_checks_freshness"] == "stale"
