"""Shared, offline Phase 2 DOM for the staged static and Streamlit surfaces."""
from __future__ import annotations

import base64
import gzip
import html
import json
from pathlib import Path
from typing import Any, Mapping

_ROOT = Path(__file__).parent
PACKAGE_LABELS = {
    "market": ("Market context", "Observed indicators and events; unavailable inputs are not invented."),
    "workbench": ("Signal workbench", "Recorded signal evidence, option contract and long-only payoff."),
    "sizing": ("Paper risk calculator", "What-if only; the one-lot and ten-share defaults never change."),
    "journal": ("Paper journal", "Recorded trade evidence and private notes kept in this browser."),
    "analytics": ("Analytics explorer", "Modeled net returns, distinct cohorts, sample sizes and uncertainty."),
    "watchlist": ("Watchlist & rules", "Private, offline rule evaluation only; no live alerts or orders."),
    "lab": ("Backtest lab", "Research only, not a recommendation. Fixed training and held-out periods."),
    "trust": ("Data trust", "Observed source times, reconciliation, build and data quality."),
    "shadow": ("Shadow studies", "Observational research, no live filter or strategy promotion."),
}


def _asset(name: str) -> str:
    path = _ROOT / name
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def phase2_parts(payload: Mapping[str, Any]) -> tuple[str, str, str, str, str]:
    """Return navigation, panels, CSS, JS, and optional head assets from public Stage payload."""
    packages = payload["packages"]
    nav, panels = [], []
    for key, (title, explanation) in PACKAGE_LABELS.items():
        if key not in packages:
            continue
        sid = "phase2-" + key
        nav.append(f'<a href="#{sid}">{html.escape(title)}</a>')
        panels.append(f'<section id="{sid}" data-section="{sid}" data-p2="{key}" aria-labelledby="{sid}-title">'
                      f'<h2 id="{sid}-title">{html.escape(title)}</h2><p class="description">{html.escape(explanation)}</p>'
                      '<p class="p2-fresh" role="status"></p><div class="p2-content"></div>'
                      '<p><a href="#dashboard-nav">Back to sections</a></p></section>')
    # No untrusted text is interpolated into script syntax. Escaping < prevents
    # script termination even if a source carries an HTML-like reason string.
    data = json.dumps(dict(payload), ensure_ascii=True, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    code = _asset("phase2_ui.js")
    for name in ("phase2_journal.js", "phase2_watchlist.js", "phase2_workbench_ui.js", "phase2_sizing_ui.js",
                 "phase2_journal_ui.js", "phase2_analytics_ui.js", "phase2_watchlist_ui.js", "phase2_lab_ui.js", "phase2_trust_ui.js",
                 "phase2_experience.js"):
        code += "\n" + _asset(name)
    if len(data.encode("utf-8")) > 100_000:
        # Exact public model, losslessly compressed in the inline HTML. No
        # request or external decompression library. Small fixtures stay plain.
        encoded = base64.b64encode(gzip.compress(data.encode("utf-8"), mtime=0)).decode("ascii")
        script = ("(async()=>{try{const bytes=Uint8Array.from(atob(" + json.dumps(encoded) +
                  "),c=>c.charCodeAt(0));const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));"
                  "window.RakingPhase2Data=JSON.parse(await new Response(stream).text());\n" + code +
                  "\n}catch(_){document.querySelectorAll('[data-p2] .p2-content').forEach(el=>{el.textContent='Phase 2 data unavailable on this browser; no live fallback.';});}})();")
    else:
        script = "window.RakingPhase2Data=" + data + ";\n" + code
    css = _asset("phase2_ui.css") + "\n" + _asset("phase2_experience.css")
    head = ('<link rel="manifest" href="manifest.webmanifest"><meta name="theme-color" content="#101827">'
            if (_ROOT.parent / "docs/next/manifest.webmanifest").is_file() else "")
    return "".join(nav), "".join(panels), css, script, head
