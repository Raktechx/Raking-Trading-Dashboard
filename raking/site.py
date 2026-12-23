"""Build the GitHub Pages dashboard from the committed public snapshot only."""
from __future__ import annotations

from pathlib import Path

from .dashboard_data import load_dashboard_snapshot
from .dashboard_static import render_static_page

DOCS = Path("docs")


def build(out: dict | None, saved: dict, market_status: str) -> Path:
    """Keep the scanner's existing call signature; never inspect live arguments."""
    del out, saved, market_status
    DOCS.mkdir(exist_ok=True)
    view = load_dashboard_snapshot(DOCS / "snapshot.json", stale_after_minutes=15)
    page = render_static_page(view)
    destination = DOCS / "index.html"
    destination.write_text(page, encoding="utf-8")
    return destination
