"""Branch-only dashboard preview. Use validated public data and existing paper results."""
from datetime import datetime
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo
import base64
import hashlib
import json
import math

from .paper_scorecards import build_scorecards
from .staging_snapshot import read_staging_snapshot
from .phase2_snapshot import FILENAME, read_phase2
from .next_dashboard_data import build_view
from .next_static import render_html

ROOT = Path(__file__).resolve().parents[1]
BOOKS = {"INDEX": "Index options", "STOCK": "Stock options", "SWING": "Equity swing"}


def _text(value):
    return escape(str(value)) if value is not None else "—"


def _money(value):
    if value is None or not math.isfinite(value):
        return "—"
    return ("−" if value < 0 else "+" if value > 0 else "") + f"₹{abs(value):,.2f}"


def _curve(series):
    points = series["points"]
    values = [p["value"] for p in points]
    if len(values) < 2 or not all(isinstance(v, (float, int)) and math.isfinite(v) for v in values):
        return ""
    lo, hi = min(0, *values), max(0, *values)
    def y(value):
        return round(106 - (value - lo) * 98 / (hi - lo or 1), 2)
    def date(point):
        return datetime.fromisoformat(point["label"]).strftime("%d %b")
    labels = [f"{date(pt)} · {_money(pt['value'])}" for pt in points]
    coords = " ".join(f"{5+310*i/(len(values)-1):.2f},{y(v)}" for i, v in enumerate(values))
    return f"""
    <svg class="trail" viewBox="0 0 320 116" role="slider" tabindex="0" aria-label="Cumulative modeled net by close"
         data-labels="{_text(json.dumps(labels))}" aria-valuemin="0" aria-valuemax="{len(points)-1}"
         aria-valuenow="{len(points)-1}" aria-valuetext="{labels[-1]}">
      <defs><linearGradient id="wash" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".32"/>
      <stop offset="1" stop-color="currentColor" stop-opacity=".01"/></linearGradient></defs>
      <path d="M5 12H315 M5 54H315 M5 100H315" stroke="currentColor" opacity=".13"/>
      <path d="M5 {y(0)}H315" stroke="currentColor" opacity=".5" stroke-dasharray="3 4"/>
      <polygon points="5,114 {coords} 315,114" fill="url(#wash)"/>
      <polyline points="{coords}" stroke="currentColor" fill="none" stroke-linejoin="round" stroke-width="2.4"/>
      <circle cx="315" cy="{y(values[-1])}" r="4" fill="currentColor"/>
    </svg><div class="ends"><span>{date(points[0])}</span><output>Tap chart · dashed zero</output><span>{date(points[-1])}</span></div>"""


def _overview(stage, view):
    stamp = stage["source_observed_at"]
    observed = datetime.fromisoformat(stamp).astimezone(ZoneInfo("Asia/Kolkata")) if stamp else None
    stamp_label = observed.strftime("%d %b %Y · %H:%M IST") if observed else "Time unknown"
    market = {True: "Market closed", False: "Market open", None: "Market unknown"}[stage["health"]["market_closed"]]
    rows = [r for r in stage["ledger"].values() if r["cohort"] == "unblocked-recorded"]
    opened = sorted((r for r in rows if r["status"] == "OPEN"), key=lambda r: r["day"] or "", reverse=True)
    daily = sum(r["day"] == observed.date().isoformat() for r in rows) if observed else "—"
    blocked = sum(r["cohort"] == "blocked-counterfactual" and r["day"] == observed.date().isoformat()
                  for r in stage["ledger"].values()) if observed else "—"
    cards = []
    for group, name in BOOKS.items():
        total = next((r for r in stage["reconciliation"] if r["group"] == group and
                      r["cohort"] == "unblocked-recorded"), None)
        if not total:
            continue
        value = total["net_pnl"] if total["closed"] and not total["missing_closed"] else None
        label = "Costs missing" if total["missing_closed"] else "No closes"
        tone = "loss" if value is not None and value < 0 else "gain" if value else ""
        sample = " · Small sample" if 0 < total["closed"] < 20 else ""
        cards.append(f'<a class="book" data-book="{group}" href="#section-2"><span><b>{name}</b><small>{total["closed"]} closed · {total["open"]} open{sample}</small></span>'
                     f'<b class="{tone}">{_money(value) if value is not None else label}</b></a>')
    signals = []
    for row in sorted(stage["ledger"].values(), key=lambda r: r["signal_time"] or "", reverse=True):
        if not observed or row["day"] != observed.date().isoformat():
            continue
        sig = stage["signals"][row["id"]]
        label = {"unblocked-recorded": "Unblocked", "blocked-counterfactual": "Blocked"}.get(
            row["cohort"], "Unclassified")
        prefix = "option_" if sig["instrument_kind"] == "option" else ""
        targets = sig.get(prefix + "targets") or []
        reason = sig.get("block_reason") or sig.get("setup")
        signals.append(f'<details><summary><b>{_text(sig.get("option_contract") or row["symbol"])}</b>'
                       f'<span>{_text(row["signal_time"])} · {label}</span></summary>'
                       f'<div class="levels">{_text(reason)}<br>Grade {_text(row["grade"])} · '
                       f'{"Premium" if prefix else "Entry"} {_text(sig.get(prefix + "entry"))} · '
                       f'Stop {_text(sig.get(prefix + "stop"))} · '
                       f'Targets {", ".join(map(_text, targets)) or "—"}</div></details>')
    positions = []
    for row in opened:
        sig = stage["signals"][row["id"]]
        option = sig["instrument_kind"] == "option"
        targets = sig.get("option_targets" if option else "targets") or []
        positions.append(f'<details><summary><b>{_text(sig.get("option_contract") or row["symbol"])}</b>'
                         f'<span>{_text(row["quantity"])} × ₹{_text(row["entry"])}</span></summary>'
                         f'<div class="levels">Entry date {_text(row["entry_day"])} · Stop {_text(row["stop"])}'
                         f' · Targets {", ".join(map(_text, targets)) or "—"}</div></details>')
    paper = next(s for s in view["sections"] if s["id"] == "paper")
    chart = next((c for c in paper["charts"] if c["title"] ==
                  "STOCK / unblocked-recorded modeled cumulative net INR" and c["points"]), None)
    plot = ""
    score = next((r for r in build_scorecards(stage["ledger"]) if r["group"] == "STOCK"
                  and r["cohort"] == "unblocked-recorded"), None)
    stats = ""
    if score and score["win_rate_pct"] is not None and score["net_r"] is not None:
        stats = (f'<div class="results"><span>Win rate <b>{score["win_rate_pct"]:.1f}%</b></span>'
                 f'<span>Net R <b>{score["net_r"]:+.2f}R</b></span></div>')
    if chart:
        net = chart["points"][-1]["value"]
        plot = f"""<div class="tile performance"><div class="kicker">Stock options · Modeled net</div>
        <div class="amount {'loss' if net < 0 else 'gain'}">{_money(net)}</div>
        <small>After costs · Unblocked paper trades</small>{_curve(chart)}{stats}</div>"""
    return f"""<div class="desk">
    <div class="session"><b>{market}</b><span>{stamp_label}</span></div>
    <div class="summary-grid"><div>{plot}
    <div class="counters"><a href="#session-signals">Session signals<b>{daily}</b><small>{blocked} blocked separately</small></a>
    <a href="#positions">Open trades<b>{len(opened)}</b><small>Unblocked only</small></a></div></div>
    <div class="tile books"><div class="kicker">Paper books · All dates</div>{''.join(cards)}
    <small>Modeled net by segment. Blocked and unclassified records excluded.</small></div></div>
    <div class="tile holdings" id="session-signals"><div class="ends"><b>Session signals</b><a href="#section-1">History →</a></div>
    {''.join(signals) or ('No signals recorded.' if observed else 'Session unavailable.')}</div>
    <div class="tile holdings" id="positions"><div class="ends"><b>Open positions</b><a href="#section-2">Ledger →</a></div>
    {''.join(positions) or 'No open unblocked positions.'}</div></div>"""


def render_preview(folder: Path = ROOT / "docs/next") -> str:
    """Build a standalone review copy without publishing or fetching market data."""
    stage = read_staging_snapshot(folder / "staging_snapshot.json")
    phase = read_phase2(folder / FILENAME, stage)
    view = build_view(stage, research_dir=ROOT / "docs/research")
    if view["meta"]["status"] != "ok":
        raise ValueError("Validated snapshot required")
    page = render_html(view, phase2=phase, include_manifest=False)
    css = Path(__file__).with_name("desk_preview.css").read_text(encoding="utf-8")
    js = Path(__file__).with_name("desk_preview.js").read_text(encoding="utf-8")
    digest = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    # Keep the original CSP and allow only this additional local script.
    page = page.replace("script-src &#x27;", f"script-src &#x27;sha256-{digest}&#x27; &#x27;", 1)
    page = page.replace("</style>", css + "</style>", 1)
    anchor = '<h2 id="heading-0">'
    if anchor not in page or digest not in page:
        raise ValueError("Presentation contract changed")
    return page.replace(anchor, _overview(stage, view) + anchor, 1).replace(
        "</body>", f"<script>{js}</script></body>", 1)


if __name__ == "__main__":
    Path("Raking-Preview.html").write_text(render_preview(), encoding="utf-8")
