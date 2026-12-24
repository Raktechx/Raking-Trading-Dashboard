"""Stage-only PWA assets and executable service worker sandbox checks."""
import json
from pathlib import Path
import shutil
import struct
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "docs/next"


def test_manifest_install_scope_and_local_icons():
    manifest = json.loads((STAGE / "manifest.webmanifest").read_text())
    assert manifest["id"] == manifest["start_url"] == manifest["scope"] == "./"
    assert manifest["display"] == "standalone"
    for item in manifest["icons"]:
        file = STAGE / item["src"]
        assert file.parent == STAGE and not file.is_symlink()
        data = file.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        width, height = struct.unpack(">II", data[16:24])
        assert item["sizes"] == f"{width}x{height}"
        assert width == height and width in (192, 512)


def test_no_direct_browser_network_hooks_or_arbitrary_markup():
    js = (ROOT / "raking/phase2_experience.js").read_text()
    assert all(x not in js for x in ("innerHTML", "eval(", "new Function(", "XMLHttpRequest", "sendBeacon", "fetch("))
    assert "/next\\/" in js and "window.isSecureContext" in js
    css = (ROOT / "raking/phase2_experience.css").read_text()
    assert "@media print" in css and "prefers-reduced-motion" in css and "url(" not in css


def test_executable_worker_cache_contract():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node not installed; browser CI independently tests the worker")
    worker = STAGE / "service-worker.js"
    code = ROOT / "tests/phase2_service_worker_unit.js"
    process = subprocess.run([node, str(code), str(worker)], capture_output=True, text=True, timeout=30)
    assert process.returncode == 0, process.stderr
    assert "offline fallback passed" in process.stdout
