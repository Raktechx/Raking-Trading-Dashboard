"""Offline checks for the rollback-only public Pages artifact; no deployment."""
import json
import os
import subprocess
from pathlib import Path

import pytest

from raking.legacy_pages_release import capture, stage
from raking.snapshot import build_snapshot

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = "<html><title>Raking the Trader</title><h2>Trading journal</h2></html>"


def fixture_root(root: Path) -> Path:
    docs = root / "docs"
    docs.mkdir()
    (docs / "index.html").write_text(ORIGINAL)
    (docs / "legacy.html").write_text(ORIGINAL + "<!-- latest legacy -->")
    snapshot = build_snapshot({}, rules_version="test", sequence=1,
                              generated_at="2026-12-24T10:22:45+00:00")
    (docs / "snapshot.json").write_text(json.dumps(snapshot))
    (docs / "trades.csv").write_text("id,day\n")
    (docs / "unrelated.txt").write_text("not part of public artifact")
    return root


def test_legacy_package_is_exact_allowlist(tmp_path):
    root = fixture_root(tmp_path)
    output = root / "artifact"
    original = capture(root)
    stage(root, output)
    assert sorted(p.name for p in output.iterdir()) == ["index.html", "snapshot.json", "trades.csv"]
    assert {p.name: p.read_bytes() for p in output.iterdir()} == original
    assert capture(root) == original
    assert capture(root, original="legacy.html")["index.html"].endswith(b"<!-- latest legacy -->")
    with pytest.raises(FileExistsError):
        stage(root, output)


@pytest.mark.parametrize("bad", ["redirect", "snapshot", "symlink", "missing"])
def test_invalid_original_asset_fails_closed(tmp_path, bad):
    root = fixture_root(tmp_path)
    docs = root / "docs"
    if bad == "redirect":
        (docs / "index.html").write_text("<html>location.replace(new URL('./next/'))</html>")
    elif bad == "snapshot":
        (docs / "snapshot.json").write_text("{}")
    elif bad == "symlink":
        (docs / "trades.csv").unlink()
        (docs / "trades.csv").symlink_to(docs / "unrelated.txt")
    else:
        (docs / "index.html").unlink()
    with pytest.raises(ValueError):
        stage(root, root / "artifact")
    assert not (root / "artifact").exists()


def test_actual_current_legacy_preflight_is_read_only():
    pair = capture(ROOT, original="legacy.html")
    assert pair["index.html"] == (ROOT / "docs/legacy.html").read_bytes()
    assert pair["snapshot.json"] == (ROOT / "docs/snapshot.json").read_bytes()


def test_rollback_missing_python_reports_clear_error_before_git(tmp_path):
    result = subprocess.run(
        ["/bin/bash", str(ROOT / "tools/rollback_live_dashboard.sh"),
         "a" * 40, "b" * 40],
        cwd=tmp_path, env={**os.environ, "PATH": str(tmp_path)},
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 1
    assert "Python 3 is required" in result.stderr
    assert not list(tmp_path.iterdir())
