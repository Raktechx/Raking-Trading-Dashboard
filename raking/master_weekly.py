"""Deterministic offline weekly research summary from committed paper data only."""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from datetime import datetime, timezone

from .phase2_shadow import weekly_shadow_section

OPTION_REPORT = "master-options.md"
SWING_REPORT = "master-swing.md"


def _digest(path: Path) -> str:
    if not path.is_file():
        return "Unavailable"
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_weekly(root: Path, destination: Path) -> None:
    """Regenerate aggregate reports in a temporary directory, then atomically publish."""
    root = root.resolve()
    with tempfile.TemporaryDirectory(prefix="raking-weekly-") as work:
        out = Path(work)
        commands = (
            [sys.executable, "-m", "raking.master_option_study",
             "--signals", str(root / "data" / "signals.json"), "--output-dir", str(out)],
            [sys.executable, "-m", "raking.master_swing_study",
             "--data-dir", str(root / "data"), "--output-dir", str(out)],
        )
        for command in commands:
            # Never run a live scan, external request, or alert. A failing
            # offline report leaves the prior weekly report intact.
            subprocess.run(command, cwd=root, check=True, timeout=300)
        summary = [
            "# Weekly walk-forward paper research",
            "",
            "Offline, descriptive and shadow-only. No strategy promotions, real orders or verified fills. "
            "Training 2026-11-16 through 2026-12-10, held-out from 2026-12-11. "
            "No inference when the necessary source evidence is missing.",
            "",
            "## Input provenance",
            "",
        ]
        for name in ("signals.json", "pullback_signals.json", "swing_events.csv", "swing_runs.csv", "swingbars_research.csv.gz"):
            summary.append(f"- `data/{name}` SHA-256: `{_digest(root / 'data' / name)}`")
        attachments: dict[Path, str] = {}
        for filename, heading, prefix in ((OPTION_REPORT, "Options study", "options"),
                                          (SWING_REPORT, "Swing study", "swing")):
            report = out / filename
            csv_name = filename.replace(".md", ".csv")
            csv_path = out / csv_name
            if not report.is_file() or not csv_path.is_file():
                raise FileNotFoundError(f"Offline {heading} report missing")
            weekly_csv = f"weekly-{prefix}.csv"
            content = report.read_text(encoding="utf-8").strip().replace(csv_name, weekly_csv)
            summary.extend(("", f"## {heading}", "", content))
            attachments[destination.parent / weekly_csv] = csv_path.read_text(encoding="utf-8")
        summary.extend(("", weekly_shadow_section(root, out / "master-swing.csv", now=datetime.now(timezone.utc)), ""))
        # Both generators and their aggregate output files are complete before
        # publishing any of the three artifacts. The workflow commits the set.
        for path, content in attachments.items():
            _replace(path, content)
        _replace(destination, "\n".join(summary))


def _replace(destination: Path, payload: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".weekly-", dir=destination.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, destination)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def main(argv: list[str] | None = None) -> int:
    """Generate the weekly aggregate Markdown report from local files."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, default=Path("docs/research/weekly.md"))
    args = parser.parse_args(argv)
    build_weekly(args.root, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
