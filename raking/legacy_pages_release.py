"""Package the current original Pages presentation, only for a reviewed rollback.

No scanner, provider, network, secrets, publishing or data mutation. The
independently approved Actions hosting route remains unchanged, including its
existing schedule, current-main race guard and restricted privileges.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .snapshot import validate_snapshot

FILES = ("index.html", "snapshot.json", "trades.csv")
MAX_BYTES = 8 * 1024 * 1024


def _read(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("Invalid public legacy presentation asset")
    with path.open("rb") as stream:
        payload = stream.read(MAX_BYTES + 1)
    if not payload or len(payload) > MAX_BYTES:
        raise ValueError("Missing or oversized public legacy presentation asset")
    return payload


def capture(root: Path, *, original: str = "index.html") -> dict[str, bytes]:
    """Validate only the three allowlisted public files; never scan or repair."""
    if original not in {"index.html", "legacy.html"}:
        raise ValueError("Unsupported original dashboard path")
    docs = root.resolve() / "docs"
    if docs.is_symlink() or not docs.is_dir():
        raise ValueError("Invalid documentation directory")
    paths = {"index.html": docs / original, "snapshot.json": docs / "snapshot.json",
             "trades.csv": docs / "trades.csv"}
    data = {name: _read(path) for name, path in paths.items()}
    html = data["index.html"].decode("utf-8")
    if ('<title>Raking the Trader</title>' not in html or ("Trading journal" not in html and "id=\"p-jrn\"" not in html)
            or "location.replace(new URL('./next/" in html):
        raise ValueError("Current original dashboard not verified")
    validate_snapshot(json.loads(data["snapshot.json"]))
    if any(_read(path) != data[name] for name, path in paths.items()):
        raise ValueError("Public input changed during capture")
    return data


def stage(root: Path, destination: Path) -> None:
    """Stage exact original HTML and current public data without modifying input."""
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    data = capture(root)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        folder = Path(tmp) / "site"
        folder.mkdir()
        for name in FILES:
            (folder / name).write_bytes(data[name])
        if capture(root) != data:
            raise ValueError("Public input changed during packaging")
        folder.rename(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    stage(Path(__file__).resolve().parents[1], parser.parse_args().destination)


if __name__ == "__main__":
    main()
