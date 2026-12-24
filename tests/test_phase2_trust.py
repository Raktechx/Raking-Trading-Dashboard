"""Data trust evidence is bounded, timestamped, reconciled and fail-closed."""
from datetime import datetime, timedelta, timezone
import gzip
import json
from pathlib import Path

import pytest

from raking.phase2_trust import _archive_quality, _freshness, _read_changelog, build_trust
from raking.staging_snapshot import StagingSnapshotError, build_staging_snapshot

NOW = datetime(2026, 12, 24, 7, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("offset,status,expected,age", [
    (0, "ok", "current", 0), (900, "ok", "current", 900),
    (901, "ok", "stale", 901), (3, "stale", "stale", 3),
    (3, "error", "unavailable", 3), (3, "unavailable", "unavailable", 3),
    (-1, "ok", "unavailable", None), (12, "market_closed", "current", 12),
])
def test_freshness(offset, status, expected, age):
    result = _freshness((NOW - timedelta(seconds=offset)).isoformat(), status, NOW, 900)
    assert result["age_seconds"] == age and result["freshness"] == expected
    assert result["stale_after_seconds"] == 900


@pytest.mark.parametrize("bad", [None, "not-a-timestamp", "2026-12-24T07:00:00", 17])
def test_missing_time_unknown(bad):
    assert _freshness(bad, "recorded", NOW, 900) == {
        "observed_at": None, "age_seconds": None, "freshness": "unknown", "stale_after_seconds": 900}


def _sample_archive(root, rows):
    target = root / "data"
    target.mkdir(exist_ok=True)
    with gzip.open(target / "swingbars_research.csv.gz", "wt", encoding="utf-8") as handle:
        handle.write("date,open,high,low,close,volume,sym\n" + "\n".join(rows) + "\n")


def test_archive_real_validator_and_absent_production_quality(tmp_path):
    _sample_archive(tmp_path, ["2026-11-10,100,110,90,105,0,NIFTY50", "2026-11-11,100,80,90,105,0,NIFTY50"])
    snapshot = build_staging_snapshot({}, generated_at=NOW, source_observed_at=NOW)
    trust = build_trust(snapshot, tmp_path, now=NOW)
    production, replay = trust["quality_log"]
    assert production["status"] == "unavailable" and production["quarantined_rows"] is None
    assert replay["status"] == "replayed" and replay["sample_rows"] == 2
    assert replay["quarantined_rows"] == 2 and replay["issues"]["invalid_ohlc"] == 1
    assert replay["missing_candle_count"] is None  # daily archive has no verified session calendar


def test_empty_archive_and_corrupt_archive(tmp_path):
    assert _archive_quality(tmp_path)["status"] == "unavailable"
    _sample_archive(tmp_path, ["2026-11-10,100,110,90,105,0,OTHER"])
    assert _archive_quality(tmp_path)["status"] == "unavailable"
    (tmp_path / "data/swingbars_research.csv.gz").write_bytes(b"bad")
    assert _archive_quality(tmp_path)["status"] == "unavailable"


def test_archive_symlink_is_refused(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "swingbars_research.csv.gz").symlink_to(tmp_path / "absent")
    assert _archive_quality(tmp_path)["status"] == "unavailable"


def test_changelog_bounded_and_no_untrusted_markup(tmp_path):
    file = tmp_path / "CHANGELOG.md"
    file.write_text("## Phase 2\n## <script>alert(1)</script>\n## token contains value\n"
                    "| P2-A | [link](https://invalid) | Market view | verified |\n"
                    "## private@example.test\n", encoding="utf-8")
    assert _read_changelog(tmp_path) == ["Phase 2", "P2-A: Market view"]
    file.write_bytes(b"x" * 100_001)
    assert _read_changelog(tmp_path) == []
    file.unlink()
    assert _read_changelog(tmp_path) == []


def test_valid_empty_vs_invalid_data(tmp_path):
    snapshot = build_staging_snapshot({}, generated_at=NOW, source_observed_at=None, source_time_basis="unavailable")
    trust = build_trust(snapshot, tmp_path, now=NOW)
    assert trust["reconciliation"]["status"] == "reconciled"
    assert trust["reconciliation"]["signal_rows"] == 0
    assert trust["reconciliation"]["cohorts"] == []
    assert trust["sources"][0]["freshness"] == "unknown"
    assert trust["sources"][-1]["stale_after_seconds"] == 600
    with pytest.raises(ValueError):
        build_trust(snapshot, tmp_path, now=NOW.replace(tzinfo=None))
    with pytest.raises(StagingSnapshotError):
        build_trust({**snapshot, "counts": {}}, tmp_path, now=NOW)


def test_real_stage_counts_recomputed(tmp_path):
    root = Path(__file__).resolve().parents[1]
    snapshot = json.loads((root / "docs/next/staging_snapshot.json").read_text())
    trust = build_trust(snapshot, tmp_path, now=datetime.fromisoformat(snapshot["generated_at"]) + timedelta(minutes=16))
    result = trust["reconciliation"]
    assert result["status"] == "reconciled"
    assert result["ledger_rows"] == result["signal_rows"] == snapshot["counts"]["signals"]
    assert all(row["snapshot"] == row["recomputed"] for row in result["counts"])
    for row in result["cohorts"]:
        assert row["monetary_match"] and row["recomputed_known_net_pnl"] == row["known_net_pnl"]
    assert trust["sources"][0]["freshness"] != "current"
