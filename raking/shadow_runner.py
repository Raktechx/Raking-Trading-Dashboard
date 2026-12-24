"""Offline daily ingestion of an already observed shadow-variant outcome report.

No provider/network/strategy/alert dependencies. The source must come from a
frozen external study; this runner does not simulate trades or supply costs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from . import shadow

SOURCE_FIELDS = {"schema_version", "shadow_variant", "shadow_spec_sha256", "shadow_session",
                 "shadow_report_observed_at", "shadow_expected_closed", "shadow_observations"}
TRADE_FIELDS = {"shadow_trade_id", "shadow_observed_at", "shadow_source", "shadow_source_sha256",
                "shadow_net_pnl", "shadow_cost_evidence_sha256"}
MAX_SOURCE_BYTES = 10 * 1024 * 1024


def _read_source(path: Path) -> tuple[dict[str, Any], str]:
    if path.is_symlink() or not path.is_file():
        raise shadow.ShadowError("Use an ordinary local source file")
    with path.open("rb") as handle:
        raw = handle.read(MAX_SOURCE_BYTES + 1)
    if len(raw) > MAX_SOURCE_BYTES:
        raise shadow.ShadowError("Source exceeds daily size bound")
    try:
        value = json.loads(raw)
    except (UnicodeError, ValueError) as exc:
        raise shadow.ShadowError("Invalid daily observation source") from exc
    if not isinstance(value, dict) or set(value) != SOURCE_FIELDS or type(value["schema_version"]) is not int or value["schema_version"] != 1:
        raise shadow.ShadowError("Daily source must use the exact allowlisted schema")
    return value, hashlib.sha256(raw).hexdigest()


def run_daily(journal: Path, variant: str, source: Path | None) -> dict[str, Any]:
    """Append one same-day batch, or an explicit unobserved coverage record.

    A missing report never creates a synthetic session or zero-result trade.
    Invalid input is rejected without journal mutation. All records in a
    valid batch are validated before the append starts.
    """
    journal = Path(journal)
    if journal.is_symlink():
        raise shadow.ShadowError("Journal must not be a symbolic link")
    shadow._variant(variant)
    now = shadow._now()
    day = now.date().isoformat()
    common = {"shadow_variant": variant, "shadow_session": day}
    if source is None:
        payloads = [{**common, "shadow_event": "coverage", "shadow_coverage": "unobserved",
                     "shadow_observed_count": 0, "shadow_unobserved_count": None,
                     "shadow_source_sha256": None}]
        count = shadow.append_daily_evidence(journal, variant=variant, spec_sha256=None, payloads=payloads)
        return {"shadow_variant": variant, "shadow_session": day, "coverage": "unobserved",
                "observed": 0, "unobserved": None, "journal_rows_appended": count}

    source = Path(source)
    if source.resolve() == journal.resolve():
        raise shadow.ShadowError("Source and journal must be separate")
    report, digest = _read_source(source)
    if report["shadow_variant"] != variant or report["shadow_session"] != day:
        raise shadow.ShadowError("Source variant or actual current date mismatch")
    spec = shadow._hash(report["shadow_spec_sha256"])
    completed = shadow._stamp(report["shadow_report_observed_at"])
    if completed.date() != now.date() or completed > now:
        raise shadow.ShadowError("Source must be observed during this same day, not future or backfilled")
    observations = report["shadow_observations"]
    expected = report["shadow_expected_closed"]
    if not isinstance(observations, list) or type(expected) is not int or expected < len(observations):
        raise shadow.ShadowError("Invalid expected versus observed coverage")
    payloads = []
    ids: set[str] = set()
    for row in observations:
        if not isinstance(row, dict) or set(row) != TRADE_FIELDS:
            raise shadow.ShadowError("Unexpected or missing trade field in source")
        trade_id = shadow._hash(row["shadow_trade_id"])
        if trade_id in ids:
            raise shadow.ShadowError("Duplicate source trade identity")
        ids.add(trade_id)
        if shadow._stamp(row["shadow_observed_at"]) > completed:
            raise shadow.ShadowError("Trade observation follows report receipt")
        payloads.append({**common, "shadow_event": "closed_trade", **row})
    missing = expected - len(observations)
    status = "complete" if missing == 0 else "partial"
    payloads.append({**common, "shadow_event": "coverage", "shadow_coverage": status,
                     "shadow_observed_count": len(observations), "shadow_unobserved_count": missing,
                     "shadow_source_sha256": digest})
    # No synthetic session for a partial source. A complete observed
    # day-close report counts even when the verified expected count is zero.
    if status == "complete":
        payloads.append({**common, "shadow_event": "session",
                         "shadow_observed_at": report["shadow_report_observed_at"],
                         "shadow_source": "observed_session_report", "shadow_source_sha256": digest})
    count = shadow.append_daily_evidence(journal, variant=variant, spec_sha256=spec, payloads=payloads)
    return {"shadow_variant": variant, "shadow_session": day, "coverage": status,
            "observed": len(observations), "unobserved": missing, "journal_rows_appended": count}


def main() -> int:
    """Run a manual offline source ingestion; no auto-registration."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal", type=Path)
    parser.add_argument("variant")
    parser.add_argument("--source", type=Path, help="Allowlisted same-day source; omit for unobserved coverage")
    args = parser.parse_args()
    try:
        print(json.dumps(run_daily(args.journal, args.variant, args.source), sort_keys=True))
    except (OSError, shadow.ShadowError):
        parser.exit(2, "Shadow source/journal rejected; no unverified evidence may count.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
