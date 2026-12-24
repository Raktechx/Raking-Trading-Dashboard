"""Render a staging-only dashboard from the shared, already-validated view model."""

from __future__ import annotations

import base64
import hashlib
import html
import json
import math
from pathlib import Path
from typing import Any


def get_tokens() -> dict[str, Any]:
    """Read the shared design tokens without network or runtime configuration."""
    return json.loads(Path(__file__).with_name("next_tokens.json").read_text(encoding="utf-8"))


def _escape(value: Any) -> str:
    return html.escape("Unavailable" if value is None else str(value), quote=True)


def _variables(values: dict[str, str], prefix: str = "") -> str:
    return ";".join(f"--{prefix}{k}:{v}" for k, v in values.items())


_CSS = """
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:1rem}
body{margin:0;color:var(--text);background:var(--background);font-family:var(--type-family);font-size:var(--type-body);line-height:1.5}
a{color:var(--accent)}a:focus-visible,button:focus-visible,select:focus-visible,input:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
button,select,input{font:inherit;color:var(--text);background:var(--surface);border:1px solid var(--border);padding:var(--space-sm);border-radius:8px;max-width:100%}
button,select{min-height:44px;cursor:pointer}header,main,footer{width:min(100% - 2rem,1340px);margin:auto}
header{padding:var(--space-lg) 0 var(--space-md)}h1,h2,h3,p{margin:0}h1{font-size:var(--type-display);line-height:1.15}h2{font-size:var(--type-heading)}h3{font-size:var(--type-body)}
.eyebrow{color:var(--accent);font-weight:700;letter-spacing:.08em;text-transform:uppercase;font-size:var(--type-small)}
.headline,.controls,.tabletools,.meta{display:flex;flex-wrap:wrap;align-items:center;gap:var(--space-sm)}
.headline{justify-content:space-between;margin:var(--space-sm) 0}.subtitle,.description,.detail,.tabletools,.meta{color:var(--muted)}
.banner{border:1px solid var(--border);background:var(--surface);padding:var(--space-md);border-radius:12px;margin:var(--space-md) 0;overflow-wrap:anywhere}
.banner[data-status=stale],.banner[data-status=unknown]{border-left:5px solid var(--warning)}
.banner[data-status=unavailable],.banner[data-status=error]{border-left:5px solid var(--danger)}
.banner[data-status=current]{border-left:5px solid var(--success)}
.meta{font-size:var(--type-small);margin-top:var(--space-sm)}
nav{display:flex;flex-wrap:wrap;gap:var(--space-sm);margin:var(--space-md) 0}
nav a[aria-current=page]{background:var(--accent);color:var(--background)}
nav a{padding:10px 12px;border:1px solid var(--border);border-radius:8px;background:var(--surface);font-weight:600;text-decoration:none}
section{margin:var(--space-xl) 0;min-width:0}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(145px,100%),1fr));gap:var(--space-sm);margin:var(--space-md) 0}
.card{min-width:0;border:1px solid var(--border);background:var(--surface);border-radius:12px;padding:var(--space-md);overflow-wrap:anywhere}
.metric-label,.detail{font-size:var(--type-small)}.metric-value{font-size:var(--type-heading);font-weight:750;font-variant-numeric:tabular-nums}
.tables,.charts{display:grid;gap:var(--space-md);margin:var(--space-md) 0}.tabletools{margin:var(--space-sm) 0;font-size:var(--type-small)}
.tablewrap{max-width:100%;overflow-x:auto;overscroll-behavior-inline:contain;border-radius:6px}
table{width:100%;border-collapse:collapse;text-align:left;font-size:var(--type-small);font-variant-numeric:tabular-nums}
th,td{border-bottom:1px solid var(--border);padding:10px 12px;vertical-align:top;min-width:86px;max-width:30em;overflow-wrap:anywhere}
th{color:var(--accent);font-weight:650}td{color:var(--text)}.empty{padding:var(--space-md);color:var(--muted)}
.chart-row{display:grid;grid-template-columns:minmax(70px,1fr) minmax(60px,2fr) minmax(55px,1fr);gap:var(--space-sm);align-items:center;margin-top:var(--space-sm);font-size:var(--type-small)}
.chart-value{text-align:right;font-variant-numeric:tabular-nums}.track{background:var(--background);height:14px;border-radius:4px;overflow:hidden;position:relative}.bar{height:100%;background:var(--accent);position:absolute;top:0}.bar.negative{background:var(--danger)}
.notes{padding-left:20px;color:var(--muted)}footer{padding:var(--space-lg) 0;color:var(--muted);font-size:var(--type-small)}[hidden]{display:none!important}
.skip{position:absolute;top:-80px;left:8px;background:var(--surface);padding:10px}.skip:focus{top:8px;z-index:99}
@media(min-width:900px){.charts{grid-template-columns:repeat(auto-fit,minmax(340px,1fr))}}
@media(print){:root{color-scheme:light}nav,.controls,.tabletools,.skip{display:none}header,main,footer{width:100%}.card,.banner{break-inside:avoid}.table-card{break-inside:auto}.tablewrap{overflow:visible}thead{display:table-header-group}tr{break-inside:avoid}table{font-size:9pt}th,td{min-width:0;padding:4px}body{background:white;color:black}section[hidden]{display:block!important}tr[data-row][hidden]{display:table-row!important}.no-matches{display:none!important}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
@media screen{html:not([data-navigation-ready]) main section[data-section]:not(:first-child){display:none}}
"""

_JS = r"""
'use strict';
const root=document.documentElement;
const navLinks=[...document.querySelectorAll('nav a')];
const sections=[...document.querySelectorAll('main section[data-section]')];
function navigate(){
  if(location.hash==='#dashboard-nav'||location.hash==='#main')return;
  const active=sections.find(s=>'#'+s.id===location.hash)||sections[0];
  if(!active)return;
  sections.forEach(s=>s.hidden=s!==active);
  navLinks.forEach(a=>{if(a.hash==='#'+active.id)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');});
}
window.addEventListener('hashchange',navigate);navigate();root.dataset.navigationReady="true";
// Use both browser media changes (including headless PDF) and native print
// events. CSS alone is not sufficient for every browser's hidden semantics.
const printMedia=window.matchMedia('print');
let printingEvent=false;
let printOriginal=null;
function syncPrint(){
  if(printMedia.matches||printingEvent){
    if(printOriginal===null){
      const all=[...sections,...document.querySelectorAll('tr[data-row]')];
      printOriginal=all.map(el=>[el,el.hidden]);
    }
    printOriginal.forEach(([el])=>{el.hidden=false;});
  }else if(printOriginal!==null){
    printOriginal.forEach(([el,hidden])=>{el.hidden=hidden;});
    printOriginal=null;
  }
}
printMedia.addEventListener('change',syncPrint);
window.addEventListener('beforeprint',()=>{printingEvent=true;syncPrint();});
window.addEventListener('afterprint',()=>{printingEvent=false;syncPrint();});
syncPrint();
const themeButton=document.getElementById('theme-toggle');
function applyTheme(light){root.dataset.theme=light?'light':'dark';themeButton.textContent=light?'Dark theme':'Light theme';themeButton.setAttribute('aria-pressed',String(light));}
applyTheme(window.matchMedia('(prefers-color-scheme: light)').matches);
themeButton.addEventListener('click',()=>applyTheme(root.dataset.theme!=='light'));
const banner=document.querySelector('.banner');
function checkFreshness(){
  const age=Date.now()-Date.parse(banner.dataset.observed);
  const badge=banner.querySelector('strong');
  const detail=banner.querySelector('.freshness-check');
  if(banner.dataset.status!=='current')return;
  if(!Number.isFinite(age)||age<0){
    banner.dataset.status='unknown';badge.textContent='Data: unknown';
    detail.textContent='Source observation time cannot be verified by this browser.';
  }else if(age>15*60*1000){
    banner.dataset.status='stale';badge.textContent='Data: stale';
    detail.textContent='Source observation exceeds the 15-minute freshness window.';
  }
  document.querySelectorAll('[data-metric="Source freshness"] .metric-value').forEach(el=>el.textContent=banner.dataset.status);
}
function checkOperations(){
  if(banner.dataset.opsFreshness!=='current')return;
  const age=Date.now()-Date.parse(banner.dataset.opsChecked);
  if(Number.isFinite(age)&&age>=0&&age<=10*60*1000)return;
  banner.dataset.opsFreshness='stale';
  document.querySelectorAll('[data-metric="Operations check"] .metric-value').forEach(el=>el.textContent=el.textContent.replace('(recorded; current)','(recorded; stale)'));
  const meta=document.querySelector('[data-meta="operations_freshness"]');
  if(meta)meta.textContent='Operations freshness: stale';
}
function checkIndexEvidence(){
  if(banner.dataset.indexFreshness!=='current')return;
  const age=Date.now()-Date.parse(banner.dataset.indexObserved);
  if(Number.isFinite(age)&&age>=0&&age<=15*60*1000)return;
  banner.dataset.indexFreshness='stale';
  document.querySelectorAll('[data-metric="Index checks freshness"] .metric-value').forEach(el=>el.textContent='stale');
  const meta=document.querySelector('[data-meta="index_checks_freshness"]');
  if(meta)meta.textContent='Index checks freshness: stale';
}
checkFreshness();checkOperations();checkIndexEvidence();setInterval(()=>{checkFreshness();checkOperations();checkIndexEvidence();},15000);
document.getElementById('print').addEventListener('click',()=>window.print());
function csvCell(s){if(typeof s==='number'&&Number.isFinite(s))return String(s);s=String(s);if(/^[\s\u0000-\u001f]*[=+@＝＋－＠-]/.test(s)||/^[\t\r\n]/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"';}
document.querySelectorAll('.table-card').forEach(card=>{
  const rows=[...card.querySelectorAll('tbody tr[data-row]')], search=card.querySelector('input'), count=card.querySelector('.row-count'), filters=[...card.querySelectorAll('select')];
  function filter(){const q=search.value.trim().toLowerCase();let n=0;rows.forEach(row=>{row.hidden=(q&&!row.textContent.toLowerCase().includes(q))||filters.some(f=>f.value&&row.cells[Number(f.dataset.column)].textContent!==f.value);if(!row.hidden)n++;});count.textContent=n+' of '+rows.length+' rows';card.querySelector('.no-matches').hidden=n>0||!rows.length;}
  search.addEventListener('input',filter);filters.forEach(f=>f.addEventListener('change',filter));filter();
  card.querySelector('.csv').addEventListener('click',()=>{
    const header=[...card.querySelectorAll('thead th')].map(cell=>cell.textContent);
    const data=[header,...rows.filter(r=>!r.hidden).map(r=>[...r.cells].map(c=>c.dataset.null==='true'?'':c.dataset.numeric==='true'?Number(c.textContent):c.textContent))];
    const blob=new Blob([data.map(row=>row.map(csvCell).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'});
    const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=card.dataset.export+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
});
"""


def _table(table: dict[str, Any], table_id: str) -> str:
    columns, rows = table.get("columns", []), table.get("rows", [])
    cells = "".join(f'<th scope="col">{_escape(col)}</th>' for col in columns)
    body = "".join("<tr data-row>" + "".join(
        ('<td' + (' data-null="true"' if value is None else '')
         + (' data-numeric="true"' if type(value) in (int, float) and math.isfinite(value) else '')
         + f'>{_escape(value)}</td>')
        for value in row
    ) + "</tr>" for row in rows)
    selects = []
    for i, col in enumerate(columns):
        if str(col).casefold().strip() not in {"asset", "asset class", "cohort", "group", "grade", "status", "side", "index", "split", "window", "recorded evidence"}:
            continue
        options = sorted({str(row[i]) for row in rows if len(row) > i and row[i] is not None})
        if not options or len(options) > 100:
            continue
        selects.append(f'<label>{_escape(col)} <select data-column="{i}"><option value="">All</option>'
                       + "".join(f'<option value="{_escape(v)}">{_escape(v)}</option>' for v in options)
                       + "</select></label>")
    empty = '<p class="empty">No records available.</p>' if not rows else ''
    return (
        f'<article class="card table-card" data-export="{_escape(table_id)}">'
        f'<h3 id="{table_id}-title">{_escape(table.get("title"))}</h3>'
        '<div class="tabletools"><label>Search <input type="search" placeholder="Filter rows"></label>'
        + "".join(selects)
        + '<button type="button" class="csv">Export CSV</button><span class="row-count" aria-live="polite"></span></div>'
        f'<div class="tablewrap" tabindex="0" role="region" aria-labelledby="{table_id}-title">'
        f'<table aria-labelledby="{table_id}-title"><thead><tr>{cells}</tr></thead><tbody>{body}</tbody></table></div>'
        f'{empty}<p class="empty no-matches" hidden>No matching records.</p></article>'
    )


def _chart(chart: dict[str, Any]) -> str:
    points = chart.get("points", [])
    numeric = [float(p["value"]) for p in points if type(p.get("value")) in (int, float)
               and math.isfinite(p["value"])]
    max_abs = max([abs(v) for v in numeric] + [1.0])
    has_negative = any(v < 0 for v in numeric)
    result = [f'<article class="card"><h3>{_escape(chart.get("title"))}</h3>']
    if numeric and len(numeric) == len(points):
        low, high = min(numeric + [0.0]), max(numeric + [0.0])
        spread = high - low or 1.0
        xs = [16 + 288 * i / max(1, len(numeric) - 1) for i in range(len(numeric))]
        ys = [126 - 108 * (n - low) / spread for n in numeric]
        coordinates = " ".join(f"{x:.2f},{y:.2f}" for x, y in zip(xs, ys))
        zero = 126 - 108 * (0 - low) / spread
        result.append(
            f'<svg role="img" aria-label="{_escape(chart.get("title"))}" viewBox="0 0 320 144" '
            'style="width:100%;max-height:220px"><title>Chronological modeled values</title>'
            f'<line x1="16" y1="{zero:.2f}" x2="304" y2="{zero:.2f}" stroke="var(--border)" stroke-dasharray="3 3"/>'
            f'<polyline points="{coordinates}" stroke="var(--accent)" stroke-width="2.5" fill="none" stroke-linejoin="round"/>'
            f'<circle cx="{xs[-1]:.2f}" cy="{ys[-1]:.2f}" r="3" fill="var(--accent)"/>'
            '</svg><p class="detail">Latest modeled value: '
            f'{_escape(points[-1]["value"])}</p><details><summary>Exact chart values</summary>')
    for p in points:
        value = p.get("value")
        valid = type(value) in (int, float) and math.isfinite(value)
        width = (abs(value) / max_abs * (50 if has_negative else 100)) if valid else 0
        start = (50 - width if value < 0 else 50) if has_negative and valid else 0
        neg = " negative" if valid and value < 0 else ""
        result.append(f'<div class="chart-row"><span>{_escape(p.get("label"))}</span>'
                      f'<div class="track" aria-hidden="true"><div class="bar{neg}" style="left:{start:.3f}%;width:{width:.3f}%"></div></div>'
                      f'<span class="chart-value">{_escape(value)}</span></div>')
    if numeric and len(numeric) == len(points):
        result.append("</details>")
    if not points:
        result.append('<p class="empty">No chart data available.</p>')
    return "".join(result) + "</article>"


def render_html(view: dict[str, Any], *, phase2: dict[str, Any] | None = None, include_manifest: bool = True, live: bool = False) -> str:
    """Render accessible, offline staging HTML from one shared dashboard view."""
    tokens = get_tokens()
    theme = (
        ":root{color-scheme:dark;" + _variables(tokens["dark"]) + ";" +
        _variables(tokens["spacing"], "space-") + ";" +
        _variables(tokens["type"], "type-") + "}"
        ":root[data-theme=light]{color-scheme:light;" + _variables(tokens["light"]) + "}"
        "@media(print){:root,:root[data-theme]{color-scheme:light;" + _variables(tokens["light"]) + "}}"
    )
    sections = view.get("sections", [])
    meta = view.get("meta", {})
    read_status = meta.get("status")
    status = (meta.get("freshness") or "unknown") if read_status == "ok" else (read_status or meta.get("freshness") or "unavailable")
    nav: list[str] = []
    content: list[str] = []
    for i, section in enumerate(sections):
        section_id = _escape(section.get("id"))
        title = _escape(section.get("title"))
        nav.append(f'<a href="#section-{i}">{title}</a>')
        source_stamp = meta.get("index_checks_observed_at") if section_id == "today" else meta.get("source_observed_at")
        source_name = "Paired staging capture (historical records may differ)" if section_id != "research" else "Recorded research archive"
        attrs = f' data-p2-source="{_escape(source_name)}" data-p2-observed="{_escape(source_stamp) if section_id != "research" else ""}" data-p2-threshold="900"'
        metrics = "".join(
            f'<article class="card" data-metric="{_escape(m.get("label"))}"{attrs}>'
            f'<p class="metric-label">{_escape(m.get("label"))}</p>'
            f'<p class="metric-value">{_escape(m.get("value"))}</p>'
            + (f'<p class="detail">{_escape(m["detail"])}</p>' if m.get("detail") is not None else "")
            + "</article>" for m in section.get("metrics", [])
        )
        tables = "".join(_table(table, f"section-{i}-table-{j}") for j, table in enumerate(section.get("tables", [])))
        charts = "".join(_chart(chart) for chart in section.get("charts", []))
        if phase2 is not None:
            tables = tables.replace('<article class="card table-card"', '<article class="card table-card"' + attrs)
            charts = charts.replace('<article class="card"', '<article class="card"' + attrs)
        notes = "".join(f'<li>{_escape(note)}</li>' for note in section.get("notes", []))
        content.append(
            f'<section id="section-{i}" data-section="{section_id}" aria-labelledby="heading-{i}">'
            f'<h2 id="heading-{i}">{title}</h2><p class="description">{_escape(section.get("description", ""))}</p>'
            + (f'<div class="metrics">{metrics}</div>' if metrics else "")
            + (f'<div class="charts">{charts}</div>' if charts else "")
            + (f'<div class="tables">{tables}</div>' if tables else "")
            + (f'<ul class="notes">{notes}</ul>' if notes else "")
            + ('<p class="empty">No data available.</p>' if not (metrics or charts or tables or notes) else "")
            + '<p><a href="#dashboard-nav">Back to sections</a></p></section>'
        )
    phase_css = phase_script = phase_head = ""
    if phase2 is not None:
        from .phase2_ui import phase2_parts

        phase_nav, phase_content, phase_css, phase_script, phase_head = phase2_parts(phase2)
        nav.append(phase_nav)
        content.append(phase_content)
        if not include_manifest:
            phase_head = ""
    metadata = "".join(f'<span data-meta="{_escape(key)}">{_escape(key.replace("_", " ").capitalize())}: {_escape(value)}</span>'
                       for key, value in meta.items() if key not in {"status", "reason", "freshness"})
    script_body = _JS + "\n" + phase_script
    if live and include_manifest:
        # Refresh the default Today panel while idle; never interrupt edits on
        # journal, calculator, watchlist, or other research panels.
        script_body += """
document.getElementById('refresh-live').addEventListener('click',()=>location.reload());
let lastInteraction = Date.now();
['pointerdown','keydown','input'].forEach(event=>document.addEventListener(event,()=>{lastInteraction=Date.now();}));
setInterval(()=>{
  if (navigator.onLine && !document.hidden && !printMedia.matches && !printingEvent &&
      ['', '#section-0'].includes(location.hash) && Date.now()-lastInteraction>=60000 &&
      (document.activeElement===document.body || document.activeElement===document.documentElement)) location.reload();
},60000);
"""
    title = "Raking | Paper dashboard" if live else "Raking | Staging paper dashboard"
    eyebrow = "Paper dashboard · observations only" if live else "Staging · Paper only"
    footer = ("Paper dashboard · no order execution · no external data requests" if live
              else "Staging preview only · no order execution · no external data requests")
    refresh = ('<button type="button" id="refresh-live">Refresh data</button>'
               '<a href="../legacy.html">Original dashboard</a>') if live and include_manifest else ""
    refresh_note = ('<p class="subtitle">Today refreshes while idle. Other panels preserve your work; use Refresh data for a new capture.</p>'
                    if live and include_manifest else "")
    csp = ""
    if phase2 is not None:
        digest = base64.b64encode(hashlib.sha256(script_body.encode("utf-8")).digest()).decode("ascii")
        policy = ("default-src 'none'; base-uri 'none'; form-action 'none'; object-src 'none'; "
                  f"script-src 'sha256-{digest}'; style-src 'unsafe-inline'; img-src 'self' data: blob:; "
                  "connect-src 'self'; manifest-src 'self'; worker-src 'self'")
        csp = f'<meta http-equiv="Content-Security-Policy" content="{html.escape(policy, quote=True)}">'
    cache_attribute = f' data-phase2-cache-version="{_escape(phase2["content_sha256"])}"' if phase2 is not None else ""
    return (
        f'<!doctype html><html lang="en" data-theme="dark"{cache_attribute}><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta name="color-scheme" content="dark light"><title>{title}</title>'
        f'{csp}{phase_head}<style>{theme}{_CSS}{phase_css}</style></head><body><a class="skip" href="#main">Skip to dashboard</a>'
        f'<header><p class="eyebrow">{eyebrow}</p><div class="headline"><h1>Raking Trading Dashboard</h1>'
        '<div class="controls"><button type="button" id="theme-toggle" aria-pressed="false">Light theme</button>'
        f'<button type="button" id="print">Print</button>{refresh}</div></div>'
        f'<p class="subtitle">Recorded and modeled paper data, not actual fills or investment advice.</p>{refresh_note}'
        f'<div class="banner" role="status" data-status="{_escape(status)}" data-read-status="{_escape(read_status)}" data-observed="{_escape(meta.get("source_observed_at"))}" data-ops-checked="{_escape(meta.get("operations_checked_at"))}" data-ops-freshness="{_escape(meta.get("operations_freshness"))}" data-index-observed="{_escape(meta.get("index_checks_observed_at"))}" data-index-freshness="{_escape(meta.get("index_checks_freshness"))}"><strong>Data: {_escape(status)}</strong>'
        f'<p>{_escape(meta.get("reason") or "No additional status information.")}</p>'
        f'<p class="freshness-check" aria-live="polite"></p><div class="meta">{metadata}</div></div><nav id="dashboard-nav" aria-label="Dashboard sections">{"".join(nav)}</nav></header>'
        '<main id="main">' + ("".join(content) if content else '<p class="empty">Dashboard data unavailable.</p>')
        + f'</main><footer>{footer}</footer>'
        f'<script>{script_body}</script></body></html>'
    )
