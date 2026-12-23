import json

import pytest

from raking import dashboard_release as release
from raking.snapshot import build_snapshot


def fixture_file(tmp_path):
    source = tmp_path / "snapshot.json"
    payload = build_snapshot({}, rules_version="sample", sequence=1,
                             generated_at="2025-01-01T09:00:00+05:30")
    source.write_text(json.dumps(payload))
    return source


def test_release_keeps_exact_snapshot_and_no_unrelated_files(tmp_path):
    source = fixture_file(tmp_path)
    (tmp_path / "private.txt").write_text("not public")
    output = tmp_path / "site"
    identity = release.stage(output, source)
    assert sorted(p.name for p in output.iterdir()) == ["index.html", "snapshot.json"]
    assert (output / "snapshot.json").read_bytes() == source.read_bytes()
    page = (output / "index.html").read_text()
    assert identity in page and "Stale snapshot" in page
    with pytest.raises(FileExistsError):
        release.stage(output, source)


def test_invalid_snapshot_never_publishes(tmp_path):
    source = fixture_file(tmp_path)
    source.write_text("{")
    with pytest.raises(ValueError):
        release.stage(tmp_path / "site", source)
    assert not (tmp_path / "site").exists()


def test_changing_snapshot_aborts_build(tmp_path, monkeypatch):
    source = fixture_file(tmp_path)

    def changed(view):
        source.write_text("{}")
        return "outdated"

    monkeypatch.setattr(release, "render_static_page", changed)
    with pytest.raises(RuntimeError, match="changed"):
        release.stage(tmp_path / "site", source)
    assert not (tmp_path / "site").exists()
