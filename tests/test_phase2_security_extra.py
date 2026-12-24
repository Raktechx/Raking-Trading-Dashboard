"""Extra strict sidecar and shared DOM contract tests."""
from copy import deepcopy
from datetime import datetime, timezone
import json
from types import SimpleNamespace

import pytest

from raking import phase2_snapshot as p2
from raking.phase2_ui import phase2_parts
from raking.staging_snapshot import build_staging_snapshot

NOW = datetime(2026, 12, 24, 8, tzinfo=timezone.utc)


def stage():
    return build_staging_snapshot({}, generated_at=NOW)


def rehash(payload):
    payload["content_sha256"] = p2._digest({k: v for k, v in payload.items() if k != "content_sha256"})
    return payload


def test_pairing_time_and_private_field_boundary(tmp_path):
    current = stage()
    sidecar = p2.build_phase2(current, tmp_path, now=NOW)
    assert sidecar["stage_sha256"] == current["content_sha256"]
    for field in ("stage_sha256", "generated_at", "source_observed_at"):
        bad = deepcopy(sidecar)
        bad[field] = "0" * 64
        rehash(bad)
        with pytest.raises(ValueError, match="pair mismatch"):
            p2.validate_phase2(bad, current)
    for key in ("api_key", "ACCESS_TOKEN", "opt_key", "instrument_key", "owner-email"):
        bad = deepcopy(sidecar)
        bad["packages"]["market"]["indices"][0][key] = "never-publish"
        rehash(bad)
        with pytest.raises(ValueError, match="field not allowed"):
            p2.validate_phase2(bad, current)
    bad = deepcopy(sidecar)
    bad["packages"]["market"]["indices"][0]["unreviewed"] = "unknown"
    rehash(bad)
    with pytest.raises(ValueError, match="invalid market context"):
        p2.validate_phase2(bad, current)
    bad = deepcopy(sidecar)
    bad["packages"]["market"]["indices"][0]["price"] = 1000
    rehash(bad)
    with pytest.raises(ValueError, match="invalid market context"):
        p2.validate_phase2(bad, current)
    with pytest.raises(ValueError, match="schema mismatch"):
        p2.validate_phase2([], current)
    with pytest.raises(ValueError, match="offset"):
        p2.build_phase2(current, tmp_path, now=NOW.replace(tzinfo=None))


def test_size_duplicate_json_malformed_and_destination(tmp_path, monkeypatch):
    current = stage()
    payload = p2.build_phase2(current, tmp_path, now=NOW)
    path = tmp_path / p2.FILENAME
    p2.write_phase2(path, payload, current)
    assert p2.read_phase2(path, current) == payload
    raw = path.read_bytes()
    wrong_path = tmp_path / "index.html"
    with pytest.raises(ValueError, match="destination"):
        p2.write_phase2(wrong_path, payload, current)
    assert not wrong_path.exists()
    duplicate = raw.replace(b'{"content_sha256":', b'{"schema_version":1,"content_sha256":', 1)
    assert duplicate != raw
    path.write_bytes(duplicate)
    with pytest.raises(ValueError, match="duplicate"):
        p2.read_phase2(path, current)
    for bad in (b"{", b"null", b"[]", b'{"bad":null}', b"\xff"):
        path.write_bytes(bad)
        with pytest.raises(ValueError):
            p2.read_phase2(path, current)
    path.write_bytes(raw)
    monkeypatch.setattr(p2, "MAX_BYTES", len(raw) - 1)
    with pytest.raises(ValueError, match="budget"):
        p2.write_phase2(path, payload, current)
    with pytest.raises(ValueError, match="not readable"):
        p2.read_phase2(path, current)
    assert path.read_bytes() == raw
    path.unlink()
    wrong_path.write_text("untouched")
    path.symlink_to(wrong_path)
    with pytest.raises(ValueError, match="destination"):
        p2.write_phase2(path, payload, current)
    assert wrong_path.read_text() == "untouched"


def test_json_values_reject_excess_and_nonfinite():
    for value in (float("nan"), float("inf"), 10**400, "x" * 12001, "\x00", {1: "nontext"}, {"x"*241: 1},
                  [0]*25001, {str(i): 0 for i in range(25001)}, tuple(), object()):
        with pytest.raises(ValueError):
            p2._value(value)
    value = {"x": True}
    for _ in range(15):
        value = {"x": value}
    with pytest.raises(ValueError, match="depth"):
        p2._value(value)
    p2._value({"allowed": [None, False, True, 0, -1.5, {"x": "legitimate"}]})
    for value in (5, "2026-12-24T08:00:00"):
        with pytest.raises(ValueError, match="timestamp"):
            p2._iso(value)


def test_reviewed_registry_signatures(tmp_path, monkeypatch):
    current = stage()
    registry = (("example_root", "fake", "root", "root"), ("example_snapshot", "fake", "snapshot", "snapshot"),
                ("example_both", "fake", "both", "both"), ("example_constant", "fake", "constant", "constant"))
    monkeypatch.setattr(p2, "BUILDERS", registry)
    functions = SimpleNamespace(
        root=lambda root, now: {"root_ok": root == tmp_path and now == NOW},
        snapshot=lambda snap: {"snapshot_ok": snap == current},
        both=lambda snap, root, now: {"both_ok": snap == current and root == tmp_path and now == NOW},
        constant=lambda: {"constant_ok": True},
    )
    monkeypatch.setattr(p2.importlib, "import_module", lambda *args, **kwargs: functions)
    projected = p2.build_phase2(current, tmp_path, now=NOW)
    assert all(list(row.values()) == [True] for row in projected["packages"].values())
    invalid = deepcopy(projected)
    invalid["packages"]["example_root"] = 0
    rehash(invalid)
    with pytest.raises(ValueError, match="package payload"):
        p2.validate_phase2(invalid, current)
    monkeypatch.setattr(p2, "BUILDERS", (("bad", "fake", "root", "unsupported"),))
    with pytest.raises(ValueError, match="Unknown package builder"):
        p2.build_phase2(current, tmp_path, now=NOW)


def test_embedded_markup_cannot_escape_script():
    hostile = '</SCRIPT><img src=x onerror=alert(1)>&"\u2028'
    payload = {"packages": {"market": {"text": hostile}, "unregistered": {"markup": hostile}},
               "source_observed_at": None}
    nav, panels, css, script, head = phase2_parts(payload)
    assert "phase2-market" in nav and "phase2-market" in panels
    assert "unregistered" not in nav and "unregistered" not in panels
    assert hostile not in script and "\\u003c/SCRIPT\\u003e" in script and "\\u0026" in script
    assert "\\u2028" in script
    assert "p2-fresh" in panels and isinstance(css, str) and isinstance(head, str)
    # The JSON string round-trips without being converted to executable markup.
    model = script.split("window.RakingPhase2Data=", 1)[1].split(";\n", 1)[0]
    assert json.loads(model) == payload
