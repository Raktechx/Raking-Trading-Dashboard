"""Read-only routing and retrieval of the public, checksum-linked dashboard pair."""
from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import requests

from .phase2_snapshot import FILENAME, read_phase2
from .staging_snapshot import read_staging_snapshot

API = "https://api.github.com/repos/Raktechx/Raking-Trading-Dashboard/commits/main"
RAW = "https://raw.githubusercontent.com/Raktechx/Raking-Trading-Dashboard/{}/docs/next/{}"
PAIR = ("staging_snapshot.json", FILENAME)
LIMIT = 8 * 1024 * 1024
_SHA = re.compile(r"[0-9a-f]{40}")

# Keep the new service worker and private browser-local settings on /next/.
# Map historical bookmarks to their closest supported new sections.
_ROUTE_SCRIPT = """'use strict';
const aliases={ov:'section-0',idx:'section-0',stk:'section-1',swg:'section-4',trd:'section-2',
jrn:'phase2-journal',rep:'phase2-analytics',flt:'section-3',pbk:'section-3'};
const key=location.hash.slice(1);
const target=Object.hasOwn(aliases,key)?aliases[key]:
(/^(section-[0-6]|phase2-(market|workbench|sizing|journal|analytics|watchlist|lab|trust|shadow))$/.test(key)?key:'section-0');
location.replace(new URL('./next/#'+target,location.href).href);
"""

def route_html() -> str:
    digest = base64.b64encode(hashlib.sha256(_ROUTE_SCRIPT.encode()).digest()).decode()
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'sha256-{digest}\'; base-uri \'none\'">'
        '<title>Raking paper trading dashboard</title></head><body>'
        '<h1>Raking paper trading dashboard</h1><p><a href="./next/">Open dashboard</a></p>'
        '<p><a href="./legacy.html">Original dashboard</a></p>'
        f'<script>{_ROUTE_SCRIPT}</script></body></html>\n'
    )


def read_pair(folder: Path) -> tuple[dict, dict]:
    stage = read_staging_snapshot(folder / PAIR[0])
    phase = read_phase2(folder / PAIR[1], stage)
    return stage, phase


def _get(session: requests.Session, url: str, *, limit: int, accept: str) -> bytes:
    # No credentials, dynamic destinations, redirects or unbounded responses.
    with session.get(url, headers={"Accept": accept}, timeout=(4, 10),
                     allow_redirects=False, stream=True) as response:
        if response.status_code != 200:
            raise ValueError("Public source unavailable")
        size = response.headers.get("Content-Length")
        if size and int(size) > limit:
            raise ValueError("Public response exceeds budget")
        result = bytearray()
        for part in response.iter_content(chunk_size=65536):
            if len(result) + len(part) > limit:
                raise ValueError("Public response exceeds budget")
            result.extend(part)
        return bytes(result)


def fetch_pair() -> tuple[str, dict, dict]:
    """Read both allowlisted files at one immutable public Git revision."""
    with requests.Session() as session:
        session.trust_env = False
        sha = _get(session, API, limit=128, accept="application/vnd.github.sha").decode("ascii").strip()
        if not _SHA.fullmatch(sha):
            raise ValueError("Unverifiable public revision")
        with TemporaryDirectory(prefix="public-dashboard-") as directory:
            folder = Path(directory)
            for name in PAIR:
                payload = _get(session, RAW.format(sha, name), limit=LIMIT, accept="application/json")
                (folder / name).write_bytes(payload)
            stage, phase = read_pair(folder)
    return sha, stage, phase
