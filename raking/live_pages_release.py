"""Package the switched public Pages presentation without deploying or scanning."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from .live_dashboard import read_pair, route_html
from .next_release import build_pair

FILES = ("index.html", "staging_snapshot.json", "phase2_snapshot.json",
         "manifest.webmanifest", "service-worker.js", "icon-192.png", "icon-512.png")


def stage(root: Path, destination: Path, *, now: datetime) -> None:
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    root = root.resolve()
    source = root / "docs" / "next"
    # CI checkout is a pinned revision. Only regenerated presentation files
    # are changed in this disposable checkout, not the public source records.
    build_pair(root, now=now, live=True)
    read_pair(source)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        site = Path(tmp) / "site"
        (site / "next").mkdir(parents=True)
        for name in FILES:
            path = source / name
            if path.is_symlink() or not path.is_file():
                raise ValueError("Missing validated public presentation asset")
            shutil.copyfile(path, site / "next" / name)
        for name in ("legacy.html", "snapshot.json", "trades.csv"):
            path = root / "docs" / name
            if path.is_symlink() or not path.is_file():
                raise ValueError("Missing public legacy presentation asset")
            shutil.copyfile(path, site / name)
        (site / "index.html").write_text(route_html(), encoding="utf-8")
        site.rename(destination)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("destination", type=Path)
    args = p.parse_args()
    stage(Path(__file__).resolve().parents[1], args.destination, now=datetime.now(timezone.utc))


if __name__ == "__main__":
    main()
