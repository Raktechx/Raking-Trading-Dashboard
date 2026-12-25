"""Contract-focused staging tests, never hit actual market or live files."""
from datetime import datetime, timezone
from pathlib import Path

import pytest

from raking.next_release import build_pair
from raking.staging_snapshot import read_staging_snapshot


def fixture_root(tmp_path: Path) -> Path:
    """Create minimal, non-live isolated inputs; legacy mismatch is honest."""
    (tmp_path / "data").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "data/signals.json").write_text("{}")
    (tmp_path / "data/pullback_signals.json").write_text('{"pending":[],"open":[],"closed":[]}')
    (tmp_path / "docs/snapshot.json").write_text("{}")
    (tmp_path / "docs/index.html").write_text("legacy untouched")
    return tmp_path


def test_build_pair(tmp_path):
    root = fixture_root(tmp_path)
    now = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)
    html, path = build_pair(root, now=now)
    snapshot = read_staging_snapshot(path)
    assert snapshot["source_observed_at"] is None
    assert snapshot["counts"]["signals"] == 0
    assert snapshot["content_sha256"] in html.read_text()
    assert sorted(p.name for p in html.parent.iterdir()) == ["index.html", "live-desk.html", "phase2_snapshot.json", "staging_snapshot.json"]
    assert (root / "docs/index.html").read_text() == "legacy untouched"
    assert (root / "docs/snapshot.json").read_text() == "{}"
    old = (html.read_bytes(), path.read_bytes())
    build_pair(root, now=now)
    assert old == (html.read_bytes(), path.read_bytes())


def test_invalid_source_preserves_existing_pair(tmp_path):
    root = fixture_root(tmp_path)
    now = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)
    html, path = build_pair(root, now=now)
    old = (html.read_bytes(), path.read_bytes())
    (root / "data/signals.json").write_text("invalid")
    with pytest.raises(ValueError):
        build_pair(root, now=now)
    assert old == (html.read_bytes(), path.read_bytes())


def test_no_symlink_destination(tmp_path):
    root = fixture_root(tmp_path)
    (root / "docs/next").symlink_to(root / "docs", target_is_directory=True)
    with pytest.raises(ValueError, match="symlink"):
        build_pair(root, now=datetime(2026, 12, 24, 6, tzinfo=timezone.utc))
