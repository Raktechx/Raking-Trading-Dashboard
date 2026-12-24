"""Weekly reporting remains offline and preserves a prior report on generator failure."""
from pathlib import Path
import subprocess

import pytest

from raking.master_weekly import build_weekly


def test_weekly_aggregate_deterministic(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    data = root / "data"
    data.mkdir(parents=True)
    (data / "signals.json").write_text("{}")
    (data / "pullback_signals.json").write_text("{}")
    destination = root / "out.md"
    calls = []
    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        out = Path(cmd[-1])
        name = "master-options.md" if "raking.master_option_study" in cmd else "master-swing.md"
        (out / name).write_text("Aggregate evidence only. [" + name.replace(".md", ".csv") + "](" + name.replace(".md", ".csv") + ")")
        (out / name.replace(".md", ".csv")).write_text("count,net\n1,0\n")
    monkeypatch.setattr("raking.master_weekly.subprocess.run", fake_run)
    build_weekly(root, destination)
    first = destination.read_bytes()
    build_weekly(root, destination)
    assert first == destination.read_bytes()
    assert b"Input provenance" in first and b"Aggregate evidence only" in first
    assert b"Unavailable" in first
    assert b"weekly-options.csv" in first and b"weekly-swing.csv" in first
    assert (destination.parent / "weekly-options.csv").read_text() == "count,net\n1,0\n"
    assert all(kwargs["check"] is True and kwargs["timeout"] == 300 for _, kwargs in calls)


def test_weekly_prior_preserved_on_failure(tmp_path, monkeypatch):
    destination = tmp_path / "weekly.md"
    destination.write_text("previous good")
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, ["offline"])
    monkeypatch.setattr("raking.master_weekly.subprocess.run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        build_weekly(tmp_path, destination)
    assert destination.read_text() == "previous good"
