"""Paired Phase 2 staging artifact and renderer safety."""
from datetime import datetime, timezone
import json

import pytest

from raking.next_release import build_pair
from raking.phase2_snapshot import FILENAME, build_phase2, read_phase2, validate_phase2
from raking.phase2_ui import phase2_parts
from raking.staging_snapshot import read_staging_snapshot

NOW = datetime(2026, 12, 24, 8, tzinfo=timezone.utc)


def _stage(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "data/signals.json").write_text("{}")
    (tmp_path / "data/pullback_signals.json").write_text('{"pending":[],"open":[],"closed":[]}')
    (tmp_path / "docs/snapshot.json").write_text("{}")
    html, path = build_pair(tmp_path, now=NOW)
    return html, path, read_staging_snapshot(path)


def test_bound_stage_artifacts_and_safe_markup(tmp_path):
    html, path, stage = _stage(tmp_path)
    sidecar = path.with_name(FILENAME)
    phase = read_phase2(sidecar, stage)
    assert phase["stage_sha256"] == stage["content_sha256"]
    assert phase["generated_at"] == stage["generated_at"]
    assert phase["source_observed_at"] == stage["source_observed_at"]
    assert "market" in phase["packages"]
    page = html.read_text()
    assert phase["content_sha256"] in page
    assert 'data-section="phase2-market"' in page
    assert 'window.RakingPhase2Data' in page
    assert phase == build_phase2(stage, tmp_path, now=NOW)
    with pytest.raises(ValueError, match="same capture time"):
        build_phase2(stage, tmp_path, now=datetime(2026, 12, 25, tzinfo=timezone.utc))


def test_sidecar_corruption_rejected(tmp_path):
    _, path, stage = _stage(tmp_path)
    file = path.with_name(FILENAME)
    phase = read_phase2(file, stage)
    invalid = dict(phase, stage_sha256="0"*64)
    with pytest.raises(ValueError, match="pair mismatch"):
        validate_phase2(invalid, stage)
    invalid = dict(phase, schema_version=2)
    with pytest.raises(ValueError, match="schema mismatch"):
        validate_phase2(invalid, stage)
    invalid = dict(phase, content_sha256="0"*64)
    with pytest.raises(ValueError, match="checksum"):
        validate_phase2(invalid, stage)
    invalid = dict(phase, packages={})
    with pytest.raises(ValueError, match="package mismatch"):
        validate_phase2(invalid, stage)
    file.write_text(json.dumps([]))
    with pytest.raises(ValueError, match="object"):
        read_phase2(file, stage)
    file.unlink()
    file.symlink_to(path)
    with pytest.raises(ValueError, match="not readable"):
        read_phase2(file, stage)


def test_unsafe_payload_is_data_not_script():
    payload = {"packages": {"market": {"text": "</script><img src=x>"}}, "source_observed_at": None}
    nav, panels, _, script, _ = phase2_parts(payload)
    assert "Market context" in nav and "phase2-market" in panels
    assert "</script><img" not in script
    assert "\\u003c/script\\u003e" in script


def test_large_public_model_losslessly_embedded_and_csp(tmp_path):
    import base64
    import gzip
    import hashlib
    import re
    from html.parser import HTMLParser
    from raking.next_static import render_html

    html, path, stage = _stage(tmp_path)
    phase = read_phase2(path.with_name(FILENAME), stage)
    phase["packages"]["market"]["test_payload"] = "<unsafe>" * 16000
    _, _, _, script, _ = phase2_parts(phase)
    encoded = re.search(r'atob\("([A-Za-z0-9+/=]+)"\)', script).group(1)
    assert json.loads(gzip.decompress(base64.b64decode(encoded))) == phase
    output = render_html({"meta": {}, "sections": []}, phase2=phase)
    class Parser(HTMLParser):
        policy = None
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == "meta" and attrs.get("http-equiv") == "Content-Security-Policy":
                self.policy = attrs["content"]
    parser = Parser(); parser.feed(output)
    body = re.search(r"<script>(.*?)</script>", output, re.S).group(1)
    digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
    assert f"script-src 'sha256-{digest}'" in parser.policy
    assert "'unsafe-eval'" not in parser.policy and "default-src 'none'" in parser.policy
