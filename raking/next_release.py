"""Build the two staging-only dashboard artifacts from one captured revision.

This CLI neither scans markets nor deploys; the legacy dashboard is never a
destination. The HTML is self-contained (no runtime fetch required) and its
snapshot hash identifies the exact independently validated JSON beside it.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import tempfile

from .staging_snapshot import build_from_files, read_staging_snapshot, write_staging_snapshot


def build_pair(root: Path, *, now: datetime) -> tuple[Path, Path]:
    """Build under root/docs/next; finish all validation before replacing artifacts."""
    from .next_dashboard_data import build_view
    from .next_static import render_html
    from .live_desk_data import build_live_model, read_source
    from .live_desk_html import render_live_desk
    from .phase2_snapshot import FILENAME, build_phase2, read_phase2, write_phase2

    root = root.resolve()
    docs = root / "docs"
    destination = docs / "next"
    if docs.is_symlink() or destination.is_symlink():
        raise ValueError("staging destination must not be a symlink")
    html_path, json_path = destination / "index.html", destination / "staging_snapshot.json"
    phase_path = destination / FILENAME
    live_path = destination / "live-desk.html"
    if any(path.is_symlink() for path in (html_path, json_path, phase_path, live_path)):
        raise ValueError("staging output must not be a symlink")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("build time must be timezone aware")
    health = root / "data/health.json"
    operations = root / "data/staging_operations.json"
    index_checks = root / "data/live_state.json"
    raw_options = read_source(root / "data/signals.json")
    raw_swing = read_source(root / "data/pullback_signals.json")
    snapshot = build_from_files(
        root / "data/signals.json", swing_path=root / "data/pullback_signals.json",
        health_path=health if health.is_file() else None,
        operations_path=operations if operations.is_file() else None,
        index_checks_path=index_checks if index_checks.is_file() else None,
        legacy_snapshot_path=docs / "snapshot.json",
        generated_at=now,
    )
    view = build_view(snapshot, now=now, research_dir=docs / "research")
    phase = build_phase2(snapshot, root, now=now)
    html = render_html(view, phase2=phase)
    # Keep original Phase 2 workbench and bookmarks intact, with a separate
    # design-D route within the staging scope. Both share the paired snapshot.
    if raw_options != read_source(root / "data/signals.json") or raw_swing != read_source(root / "data/pullback_signals.json"):
        raise ValueError("Live Desk source changed during capture")
    live_desk = render_live_desk(build_live_model(snapshot, raw_options, raw_swing, phase, now=now))
    html = html.replace('<div class="controls">', '<div class="controls"><a href="live-desk.html">Live Desk D preview</a>', 1)
    # Hash marker is safe hex emitted by the validated staging contract.
    marker = f'<!-- staging snapshot content_sha256: {snapshot["content_sha256"]} -->\n<!-- phase2 snapshot content_sha256: {phase["content_sha256"]} -->\n'
    html = html.rstrip() + "\n" + marker
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".next-build-", dir=destination) as temporary:
        work = Path(temporary)
        prepared_json, prepared_html = work / json_path.name, work / html_path.name
        prepared_phase = work / phase_path.name
        prepared_live = work / live_path.name
        write_staging_snapshot(prepared_json, snapshot)
        write_phase2(prepared_phase, phase, snapshot)
        if read_phase2(prepared_phase, snapshot) != phase:
            raise ValueError("Phase 2 round-trip mismatch")
        if read_staging_snapshot(prepared_json) != snapshot:
            raise ValueError("staging round-trip mismatch")
        prepared_html.write_text(html, encoding="utf-8")
        prepared_live.write_text(live_desk, encoding="utf-8")
        # Both files have been built and validated. The static HTML embeds its own
        # model and remains self-contained even if interrupted between replacements.
        os.replace(prepared_json, json_path)
        os.replace(prepared_phase, phase_path)
        os.replace(prepared_live, live_path)
        os.replace(prepared_html, html_path)
    return html_path, json_path


def main(argv: list[str] | None = None) -> int:
    """Run a local staging build only; refuse any other destination."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("docs/next"))
    parser.add_argument("--generated-at", help="Optional explicit reproducibility timestamp (UTC offset required).")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    if args.output_dir.resolve() != (root / "docs/next").resolve():
        parser.error("output directory must be this checkout's docs/next")
    try:
        now = (datetime.fromisoformat(args.generated_at.replace("Z", "+00:00"))
               if args.generated_at else datetime.now(timezone.utc))
        html, snapshot = build_pair(root, now=now)
    except (OSError, TypeError, ValueError, OverflowError):
        parser.exit(1, "Staging dashboard build failed; no live files changed.\n")
    print(f"Staging pair built: {html.relative_to(root)}, {snapshot.relative_to(root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
