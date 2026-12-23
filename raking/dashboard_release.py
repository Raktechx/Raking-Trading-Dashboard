"""Build a fresh Pages directory from one validated public snapshot.

Run python -m raking.dashboard_release OUTPUT_DIRECTORY from the project root.
No scanner imports, workflow changes, network calls or edits to source data.
"""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from .dashboard_data import DEFAULT_SNAPSHOT_PATH, load_dashboard_snapshot
from .dashboard_static import render_static_page


def stage(destination: Path, source: Path = DEFAULT_SNAPSHOT_PATH) -> str:
    """Stage exactly two public files. Refuse invalid inputs and existing releases."""
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    payload = source.read_bytes()
    with TemporaryDirectory(dir=destination.parent) as tmp:
        folder = Path(tmp) / "site"
        folder.mkdir()
        snapshot = folder / "snapshot.json"
        snapshot.write_bytes(payload)
        view = load_dashboard_snapshot(snapshot, stale_after_minutes=15)
        if view["status"] == "unavailable":
            raise ValueError(view["reason"])
        page = render_static_page(view)
        (folder / "index.html").write_text(page, encoding="utf-8")
        if source.read_bytes() != payload:
            raise RuntimeError("Snapshot changed during build. Retry from the current revision.")
        folder.rename(destination)
    return view["snapshot_id"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    print(stage(parser.parse_args().destination))
