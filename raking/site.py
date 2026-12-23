"""Build the GitHub Pages dashboard from the committed public snapshot only."""
from __future__ import annotations

from pathlib import Path

from .dashboard_data import load_dashboard_snapshot
from .dashboard_static import render_static_page

DOCS = Path("docs")
LIVE_SUMMARY = Path("LIVE.md")


def build(out: dict | None, saved: dict, market_status: str) -> Path:
    """Keep the scanner's existing call signature; never inspect live arguments."""
    del out, saved, market_status
    DOCS.mkdir(exist_ok=True)
    view = load_dashboard_snapshot(DOCS / "snapshot.json", stale_after_minutes=15)
    destination = DOCS / "index.html"
    destination.write_text(render_static_page(view), encoding="utf-8")
    LIVE_SUMMARY.write_text(
        "# Raking Trading Dashboard\n\n"
        "The snapshot-backed dashboard is published at [docs/index.html](docs/index.html).\n\n"
        "The page reads only [docs/snapshot.json](docs/snapshot.json); if the snapshot is missing, "
        "corrupt or stale, its status is shown explicitly.\n",
        encoding="utf-8",
    )
    return destination
