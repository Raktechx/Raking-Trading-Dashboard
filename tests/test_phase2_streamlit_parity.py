"""Actual staged public model parity between static and Streamlit rendering."""
import base64
import gzip
import json
from pathlib import Path
import re

from streamlit.testing.v1 import AppTest

from raking.phase2_snapshot import read_phase2
from raking.staging_snapshot import read_staging_snapshot


def _embedded(markup):
    packed = re.search(r'atob\("([A-Za-z0-9+/=]+)"\)', markup)
    if packed:
        return json.loads(gzip.decompress(base64.b64decode(packed.group(1))))
    match = re.search(r'window\.RakingPhase2Data=(.+?);\n', markup)
    assert match
    return json.loads(match.group(1))


def test_actual_staged_phase2_static_streamlit_payload_parity():
    root = Path(__file__).resolve().parents[1]
    folder = root / "docs/next"
    stage = read_staging_snapshot(folder / "staging_snapshot.json")
    payload = read_phase2(folder / "phase2_snapshot.json", stage)
    static = (folder / "index.html").read_text(encoding="utf-8")
    assert _embedded(static) == payload
    at = AppTest.from_file(str(root / "pages/next.py"), default_timeout=30).run()
    assert not at.exception
    assert "Trader workbench" in [tab.label for tab in at.tabs]
    frames = [item.proto.srcdoc for item in at.get("iframe") if item.proto.srcdoc]
    phase_frames = [frame for frame in frames if "RakingPhase2Data" in frame]
    assert len(phase_frames) == 1
    assert _embedded(phase_frames[0]) == payload
    assert 'rel="manifest"' not in phase_frames[0]  # only actual static stage can install
