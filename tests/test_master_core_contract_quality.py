"""Offline regression tests for public contract validation and command-line boundaries."""
from datetime import datetime, timedelta
import json
from unittest.mock import Mock
import subprocess

import pytest
import requests

from raking import staging_snapshot as stage, ledger_backup as backup, operations_health as ops
from test_staging_snapshot import built, options, rehash, NOW
from test_ledger_backup import snapshot, SHA, rehash as rehash_backup


def test_staging_cli_preserves_source_and_fails_closed_on_overlap(tmp_path, capsys):
    source = tmp_path / "options.json"
    source.write_text(json.dumps(options()))
    original = source.read_bytes()
    target = tmp_path / "stage" / "staging_snapshot.json"
    args = ["--options", str(source), "--generated-at", NOW.isoformat(),
            "--source-observed-at", NOW.isoformat()]
    assert stage.main([*args, "--output", str(target)]) == 0
    artifact = stage.read_staging_snapshot(target)
    assert artifact["source_freshness_at_build"] == "current"
    assert len(capsys.readouterr().out.strip()) == 64
    with pytest.raises(SystemExit, match="1"):
        stage.main([*args, "--output", str(source)])
    assert source.read_bytes() == original


def test_staging_atomic_replace_failure_preserves_existing(tmp_path, monkeypatch):
    path = tmp_path / "staging_snapshot.json"
    data = built()
    stage.write_staging_snapshot(path, data)
    original = path.read_bytes()
    monkeypatch.setattr(stage.os, "replace", Mock(side_effect=OSError("disk failure")))
    with pytest.raises(OSError):
        stage.write_staging_snapshot(path, data)
    assert path.read_bytes() == original
    assert sorted(p.name for p in tmp_path.iterdir()) == ["staging_snapshot.json"]


@pytest.mark.parametrize("mutator", [
    lambda d: d.update(schema_version=True),
    lambda d: d.update(source_time_basis="explicit_observation"),
    lambda d: d.update(source_freshness_at_build="current"),
    lambda d: d["signals"]["a"].update(quantity=10),
    lambda d: d["signals"]["a"].update(conditions=[{"name":"fixture","status":"met","source":"checks"}]),
    lambda d: d["ledger"]["a"].update(day="2026-12-22"),
    lambda d: d["ledger"]["a"].update(status="OPEN"),
    lambda d: d["ledger"]["c"].update(net_r=1),
    lambda d: d["ledger"]["a"].update(time_in_trade_minutes=1),
    lambda d: d.update(operations={"schema_version": 1}),
])
def test_staging_rejects_independently_rehashed_metadata_and_evidence(mutator):
    data = built()
    mutator(data)
    rehash(data)
    with pytest.raises(stage.StagingSnapshotError):
        stage.validate_staging_snapshot(data)


def test_explicit_condition_evidence_roundtrip_and_duplicate_rejection():
    raw = options()
    raw["a"]["conditions"] = {"volume": True, "trend": False}
    d = stage.build_staging_snapshot(raw, generated_at=NOW)
    conditions = d["signals"]["a"]["conditions"]
    assert {c["name"]: c["status"] for c in conditions} == {"trend":"failed","volume":"met"}
    conditions.append(dict(conditions[0]))
    rehash(d)
    with pytest.raises(stage.StagingSnapshotError):
        stage.validate_staging_snapshot(d)


@pytest.mark.parametrize("mutator", [
    lambda d: d.update(backup_version=True),
    lambda d: d.update(source_commit="not-a-commit"),
    lambda d: d.update(ledger=[]),
    lambda d: d.update(captured_at=(NOW-timedelta(days=10)).isoformat()),
    lambda d: next(iter(d["ledger"].values())).update(id="different"),
    lambda d: next(iter(d["ledger"].values())).update(cost_coverage="MISSING"),
    lambda d: next(iter(d["ledger"].values())).update(status="OPEN"),
    lambda d: next(iter(d["ledger"].values())).update(stop=None),
])
def test_backup_semantic_validation_even_with_fresh_hash(mutator):
    source = snapshot()
    data = backup.build_backup(source, captured_at=datetime.fromisoformat(source["generated_at"]), source_commit=SHA)
    mutator(data)
    rehash_backup(data)
    with pytest.raises(stage.StagingSnapshotError):
        backup.validate_backup(data)


def test_backup_cli_export_verify_and_no_overwrite(tmp_path, capsys):
    root = tmp_path / "repo"
    (root / "data").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "docs/snapshot.json").write_text("{}")  # untrusted legacy timestamp remains unavailable
    (root / "data/signals.json").write_text("{}")
    (root / "data/pullback_signals.json").write_text('{"pending":[],"open":[],"closed":[]}')
    output = tmp_path / "out"
    output.mkdir()
    args = ["--root", str(root), "--output-dir", str(output), "--source-commit", SHA]
    assert backup.main(args) == 0
    target, = output.glob("ledger-*.json")
    original = target.read_bytes()
    assert backup.main(["--verify", str(target)]) == 0
    with pytest.raises(SystemExit, match="1"):
        backup.main(args)
    assert target.read_bytes() == original
    assert "verified" in capsys.readouterr().out


def test_operations_read_only_queries_with_bad_provider_and_oversized_run(monkeypatch):
    requests_get = Mock(side_effect=requests.RequestException("fixture offline"))
    monkeypatch.setattr(requests, "get", requests_get)
    assert ops.fetch_sessions(NOW) is None
    requests_get.assert_called_once()
    assert requests_get.call_args.kwargs["timeout"] == 8
    assert "Authorization" not in requests_get.call_args.kwargs["headers"]
    samples = [subprocess.CompletedProcess([], 0, '[{"status":"queued"}]'),
               subprocess.TimeoutExpired("gh", 10),
               subprocess.CompletedProcess([], 0, "x" * 32001)]
    execute = Mock(side_effect=samples + [subprocess.CompletedProcess([], 1, "invalid")] * (len(ops.WORKFLOWS)-3))
    monkeypatch.setattr(ops.subprocess, "run", execute)
    assert ops.fetch_runs() == {ops.WORKFLOWS[0]: {"status":"queued"}}
    for call in execute.call_args_list:
        assert call.args[0][:3] == ["gh", "run", "list"]
        assert call.kwargs["timeout"] == 10


def test_operations_cli_only_writes_staging_health(monkeypatch, tmp_path, capsys):
    state = tmp_path / "live_state.json"
    state.write_text('{"updated":"2026-12-23 11:00:00"}')
    health = tmp_path / "health.json"
    health.write_text("broken")
    monkeypatch.setattr(ops, "fetch_runs", lambda: {})
    monkeypatch.setattr(ops, "fetch_sessions", lambda _: None)
    assert ops.main(["--data-dir", str(tmp_path)]) == 0
    payload = json.loads((tmp_path / "staging_operations.json").read_text())
    ops.validate_operations(payload)
    assert state.read_text() == '{"updated":"2026-12-23 11:00:00"}'
    assert health.read_text() == "broken"
    assert "Allowlisted" in capsys.readouterr().out
    monkeypatch.setattr(ops.os, "replace", Mock(side_effect=OSError("disk failure")))
    with pytest.raises(SystemExit, match="1"):
        ops.main(["--data-dir", str(tmp_path)])
    assert json.loads((tmp_path / "staging_operations.json").read_text()) == payload
    assert not list(tmp_path.glob(".staging-operations-*"))


@pytest.mark.parametrize("field,value", [
    ("score", True), ("score", 101), ("option_entry", -1), ("lot_size", False),
    ("option_expiry", 123), ("option_expiry", "2026-12-2"), ("option_expiry","2026-02-30"),
    ("targets","wrong"), ("targets",[None]), ("reasons",10), ("blocked",1),
    ("timestamp","2026-12-23 09:35"), ("cost_unavailable_reason",None)
])
def test_signal_public_types_rejected_before_render(field, value):
    data = built()
    data["signals"]["a"][field] = value
    rehash(data)
    with pytest.raises(stage.StagingSnapshotError):
        stage.validate_staging_snapshot(data)


@pytest.mark.parametrize("field,value", [
    ("missing_reason","invalid_cost_input"), ("net_basis",None), ("cost_coverage","MISSING"),
    ("model","equity-unverified-costs"), ("exit_day","2026-12-24"), ("fees",None),
    ("exit_time","9:00"), ("exit_time","29:00")
])
def test_option_ledger_type_and_model_consistency(field, value):
    data = built()
    data["ledger"]["a"][field] = value
    rehash(data)
    with pytest.raises(stage.StagingSnapshotError):
        stage.validate_staging_snapshot(data)


def test_equity_staging_not_option_or_options_cohort():
    data = built()
    key = next(key for key, sig in data["signals"].items() if sig["instrument_kind"]=="equity_swing")
    data["signals"][key]["lot_size"] = 100
    rehash(data)
    with pytest.raises(stage.StagingSnapshotError):
        stage.validate_staging_snapshot(data)
    data = built()
    data["ledger"][key]["model"] = "option-paper-0.5pct-per-side"
    rehash(data)
    with pytest.raises(stage.StagingSnapshotError):
        stage.validate_staging_snapshot(data)
    data = built()
    data["ledger"][key]["cohort"] = "blocked-counterfactual"
    rehash(data)
    with pytest.raises(stage.StagingSnapshotError):
        stage.validate_staging_snapshot(data)


@pytest.mark.parametrize("health", [[], {"sources":None,"components":{}}, {"sources":{"NIFTY":[]}, "components":{}}])
def test_wrong_health_structure_fails_closed(health):
    with pytest.raises(stage.StagingSnapshotError):
        stage.build_staging_snapshot({}, generated_at=NOW, health=health)


def test_invalid_metadata_no_source_observation_or_raw_fields(tmp_path):
    source, legacy, operations = (tmp_path / name for name in ("source.json","legacy.json","ops.json"))
    source.write_text(json.dumps(options()))
    legacy.write_text("malformed")
    operations.write_text('{"forged":"private"}')
    result = stage.build_from_files(source, generated_at=NOW, legacy_snapshot_path=legacy, operations_path=operations)
    assert result["source_observed_at"] is None and result["operations"] is None
    assert "forged" not in stage.canonical_staging_json(result)
    source.write_text("[]")
    with pytest.raises(stage.StagingSnapshotError):
        stage.build_from_files(source, generated_at=NOW)


def test_operations_invalid_market_and_origins_rejected():
    for mutate in (
        lambda d:d.update(schema_version=True),
        lambda d:d.update(market_state="invalid"),
        lambda d:d.update(checked_at="2026-12-23T11:30:00+05:30"),
        lambda d:d.update(session_started_at="2026-12-23T10:00:00+00:00"),
        lambda d:d["scan"].update(source="health"),
        lambda d:d["runs"].pop(next(iter(d["runs"]))),
        lambda d:d["runs"][next(iter(d["runs"]))].update(status="completed"),
    ):
        value = ops.build_operations(now=NOW)
        mutate(value)
        with pytest.raises(ValueError):
            ops.validate_operations(value)


def test_staging_hash_identity_and_format_are_independently_enforced():
    data = built()
    data["source_id"] = "0" * 64
    rehash(data, source=False)
    with pytest.raises(stage.StagingSnapshotError, match="source identity"):
        stage.validate_staging_snapshot(data)
    data = built()
    data["content_sha256"] = "invalid"
    with pytest.raises(stage.StagingSnapshotError, match="checksum format"):
        stage.validate_staging_snapshot(data)


def test_nonstandard_timestamp_and_nonfinite_json_rejected():
    data = built()
    data["generated_at"] = NOW.strftime("%Y-%m-%dT%H:%M:%SZ")
    rehash(data)
    with pytest.raises(stage.StagingSnapshotError):
        stage.validate_staging_snapshot(data)
    with pytest.raises(stage.StagingSnapshotError):
        stage.canonical_staging_json({"value": float("nan")})
    with pytest.raises(stage.StagingSnapshotError):
        stage.build_staging_snapshot({}, generated_at=123)
