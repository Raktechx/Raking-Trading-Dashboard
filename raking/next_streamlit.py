"""Snapshot-only Streamlit staging renderer using the shared next view model."""
from __future__ import annotations

import csv
import io
import json
import math
from pathlib import Path
import re
from typing import Any, Mapping

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "docs" / "next" / "staging_snapshot.json"
RESEARCH = ROOT / "docs" / "research"
TOKENS = Path(__file__).with_name("next_tokens.json")
SECTION_IDS = ("today", "signals", "paper", "strategies", "swing", "research", "system")
SECTION_TITLES = ("Today", "Signals", "Paper Trades", "Strategies", "Swing", "Research", "System")
COLORS = ("background", "surface", "text", "muted", "accent", "border", "success", "warning", "danger")


def _display(value: Any) -> str:
    """Preserve a model value, with null/non-finite explicitly unavailable."""
    if value is None:
        return "Unavailable"
    if isinstance(value, float) and not math.isfinite(value):
        return "Unavailable"
    return str(value)


def _finite_number(value: Any) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _csv_cell(value: Any) -> str | int | float:
    """Neutralize spreadsheet formulas in text; preserve genuine numeric cells."""
    if type(value) is int or (type(value) is float and math.isfinite(value)):
        return value
    text = _display(value)
    # Excel and other spreadsheet apps may ignore leading whitespace or
    # accept control characters before constructing a formula.
    if text.startswith(("\t", "\r", "\n")) or text.lstrip().lstrip("\ufeff").lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
        return "'" + text
    return text


def csv_bytes(columns: list[str], rows: list[list[Any]]) -> bytes:
    """Generate UTF-8 CSV only from current view-model table cells."""
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow([_csv_cell(c) for c in columns])
    for row in rows:
        writer.writerow([_csv_cell(value) for value in row])
    return out.getvalue().encode("utf-8")


def _theme_css(theme: str) -> str:
    """Use only reviewed local design tokens in the CSS; no model HTML."""
    tokens = json.loads(TOKENS.read_text(encoding="utf-8"))
    colors = tokens["dark" if theme == "Dark" else "light"]
    if set(colors) != set(COLORS) or any(not re.fullmatch(r"#[0-9a-fA-F]{6}", v) for v in colors.values()):
        raise ValueError("Invalid palette")
    spacing, typography = tokens["spacing"], tokens["type"]
    if any(not re.fullmatch(r"\d+(?:\.\d+)?(?:px|rem)", spacing[k])
           for k in ("xs", "sm", "md", "lg", "xl")):
        raise ValueError("Invalid spacing")
    if any(not re.fullmatch(r"\d+(?:\.\d+)?rem", typography[k])
           for k in ("small", "body", "heading", "display")):
        raise ValueError("Invalid type scale")
    family = typography["family"]
    if not re.fullmatch(r"[A-Za-z0-9 ,'\-]+", family):
        raise ValueError("Invalid font list")
    color_vars = ";".join(f"--next-{k}:{v}" for k, v in colors.items())
    space_vars = ";".join(f"--next-space-{k}:{spacing[k]}" for k in ("xs", "sm", "md", "lg", "xl"))
    type_vars = ";".join(f"--next-type-{k}:{typography[k]}" for k in ("small", "body", "heading", "display"))
    return f"""<style>
:root{{{color_vars};{space_vars};{type_vars};--next-family:{family};color-scheme:{theme.lower()}}}
[data-testid="stAppViewContainer"],[data-testid="stMain"]{{background:var(--next-background);color:var(--next-text);font-family:var(--next-family)}}
[data-testid="stHeader"]{{background:var(--next-background);color:var(--next-text)}}
[data-testid="stMainBlockContainer"]{{max-width:1280px;padding:var(--next-space-lg);font-size:var(--next-type-body)}}
[data-testid="stMain"] h1{{font-size:var(--next-type-display);color:var(--next-text);letter-spacing:-.025em}}
[data-testid="stMain"] h2,[data-testid="stMain"] h3{{font-size:var(--next-type-heading);color:var(--next-text)}}
[data-testid="stMain"] p,[data-testid="stMain"] label{{color:var(--next-text)}}
[data-testid="stMain"] [data-testid="stCaptionContainer"] p{{color:var(--next-muted);font-size:var(--next-type-small)}}
[data-testid="stMetric"]{{background:var(--next-surface);border:1px solid var(--next-border);border-radius:12px;padding:var(--next-space-md);overflow-wrap:anywhere}}
[data-testid="stMetricValue"]{{color:var(--next-text);white-space:normal;overflow-wrap:anywhere}}
.stTabs [role="tablist"]{{overflow-x:auto;white-space:nowrap}}
.stTabs [role="tab"]{{color:var(--next-muted);min-height:44px;padding:0 var(--next-space-md)}}
.stTabs [aria-selected="true"]{{color:var(--next-accent);border-bottom:2px solid var(--next-accent)}}
[data-testid="stMain"] :focus-visible{{outline:2px solid var(--next-accent);outline-offset:3px}}
@media (max-width:600px){{
  [data-testid="stMainBlockContainer"]{{padding:var(--next-space-sm)}}
  [data-testid="stMain"] h1{{font-size:var(--next-type-heading)}}
  [data-testid="stHorizontalBlock"]{{flex-direction:column;gap:var(--next-space-sm)}}
  [data-testid="stColumn"]{{width:100%!important;min-width:0!important;flex:auto!important}}
  [data-testid="stDataFrame"]{{max-width:100%;overflow:auto}}
}}
@media print{{
  [data-testid="stHeader"],[data-testid="stSidebar"],[data-testid="stSelectbox"],[data-testid="stTextInput"],
  [data-testid="stDownloadButton"],[role="tablist"]{{display:none!important}}
  [data-testid="stMain"]{{background:#fff!important;color:#000!important}}
  [data-testid="stMain"] *{{color:#000!important;box-shadow:none!important}}
  [data-testid="stMetric"]{{background:#fff!important}}
}}
</style>"""


def _table(table: Mapping[str, Any], *, section_id: str, index: int) -> None:
    title = _display(table.get("title"))
    st.subheader(title)
    columns, rows = table.get("columns"), table.get("rows")
    if (not isinstance(columns, list) or not all(isinstance(c, str) for c in columns) or
            len(set(columns)) != len(columns) or not isinstance(rows, list) or
            any(not isinstance(r, list) or len(r) != len(columns) for r in rows)):
        st.info("Table unavailable.")
        return
    key = f"next-{section_id}-{index}"
    query = st.text_input(f"Search {title}", key=key + "-search", max_chars=200).strip().casefold()
    filter_cols = [c for c in columns if c in {"Group", "Cohort", "Grade", "Status", "Split", "Evidence", "Index", "Window", "Side", "Recorded evidence"}]
    field = st.selectbox(f"Filter {title} by", (None, *filter_cols), format_func=lambda v: v or "All columns",
                         key=key + "-filter") if filter_cols and rows else None
    field_index = columns.index(field) if field else None
    selection = None
    if field_index is not None:
        choices = sorted({_display(row[field_index]) for row in rows})
        selection = st.selectbox(f"{field} value", (None, *choices), format_func=lambda v: v or "All values",
                                 key=key + "-value-" + str(field_index))
    matched = [r for r in rows if (not query or any(query in _display(value).casefold() for value in r))
               and (selection is None or _display(r[field_index]) == selection)]
    st.caption(f"{len(matched)} of {len(rows)} records shown. Metrics above remain unchanged. Formula-like text is prefixed for safe spreadsheet export.")
    if matched:
        # Treat table values as display strings to avoid Arrow mixed-type
        # coercion altering numeric values or mistaking missing data for zero.
        frame = pd.DataFrame([[str(_csv_cell(v)) for v in row] for row in matched], columns=[str(_csv_cell(c)) for c in columns])
        st.dataframe(frame, hide_index=True, width="stretch")
    else:
        st.info("No matching records." if rows else "No records supplied for this table.")
    st.download_button(f"Export {title} CSV", data=csv_bytes(columns, matched),
                       file_name=f"next-{section_id}-{index + 1}.csv", mime="text/csv", key=key + "-csv")


def _chart(chart: Mapping[str, Any], *, color: str) -> None:
    title = _display(chart.get("title"))
    st.subheader(title)
    points = chart.get("points")
    if not isinstance(points, list) or not points:
        st.info("Chart unavailable: no observed points.")
        return
    if any(not isinstance(p, Mapping) or not isinstance(p.get("label"), str)
           or not _finite_number(p.get("value")) for p in points):
        st.info("Chart unavailable: incomplete or invalid observed values; no interpolation.")
        return
    frame = pd.DataFrame({"label": [p["label"] for p in points], "value": [p["value"] for p in points]})
    st.line_chart(frame.set_index("label"), color=color)
    with st.expander(f"{title} data values"):
        st.dataframe(frame, hide_index=True, width="stretch")


def _section(section: Mapping[str, Any], *, section_id: str, color: str) -> None:
    st.header(_display(section.get("title")))
    if section.get("description"):
        st.caption(_display(section["description"]))
    metrics = section.get("metrics")
    if isinstance(metrics, list):
        # Limit desktop rows to three; shared token CSS stacks on narrow screens.
        for start in range(0, len(metrics), 3):
            chunk = metrics[start:start + 3]
            for col, metric in zip(st.columns(len(chunk)), chunk):
                if isinstance(metric, Mapping):
                    with col:
                        st.metric(_display(metric.get("label")), _display(metric.get("value")))
                        if metric.get("detail"):
                            st.caption(_display(metric["detail"]))
    for note in section.get("notes", []):
        st.caption(_display(note))
    for index, table in enumerate(section.get("tables", [])):
        if isinstance(table, Mapping):
            _table(table, section_id=section_id, index=index)
    for chart in section.get("charts", []):
        if isinstance(chart, Mapping):
            _chart(chart, color=color)


def render_view(view: Mapping[str, Any], *, phase2: dict[str, Any] | None = None) -> None:
    """Render a prevalidated common model; only local design tokens are read."""
    st.title("Next dashboard · STAGING")
    st.caption("Paper research only. This separate page does not replace the live dashboard.")
    theme = st.selectbox("Theme", ("Dark", "Light"), key="next-theme")
    try:
        st.html(_theme_css(theme))
        color = json.loads(TOKENS.read_text(encoding="utf-8"))[theme.lower()]["accent"]
    except (OSError, ValueError, KeyError, TypeError):
        st.warning("Staging design tokens unavailable; using default interface.")
        color = "#8BC8FE"

    meta = view.get("meta", {}) if isinstance(view, Mapping) else {}
    if not isinstance(meta, Mapping):
        meta = {}
    status = meta.get("status", meta.get("snapshot_status", "unavailable"))
    freshness = meta.get("freshness", "unknown")
    if status in {"unavailable", "error", "invalid"}:
        st.error("Staging data unavailable. No live data is used as fallback.")
    elif status == "stale" or freshness == "stale":
        st.warning("Stale staging snapshot. Values are not fresh; review source timestamps.")
    else:
        st.caption(f"Snapshot status: {_display(status)}")
    st.caption(f"Source freshness: {_display(freshness)}")
    if meta.get("reason") == "previous_good_staging_fallback":
        st.warning("Previous-good staging fallback; current source may be unavailable.")
    # Deliberate allowlist: never render arbitrary metadata keys or paths.
    for key, label in (("snapshot_id", "Snapshot ID"), ("generated_at", "Generated"),
                       ("source_observed_at", "Source observed"), ("market_date", "Market date"),
                       ("rules_version", "Rules version"), ("version", "Contract version"),
                       ("schema_version", "Schema version"), ("operations_checked_at", "Operations checked"),
                       ("operations_freshness", "Operations freshness"), ("index_checks_observed_at", "Index checklist observed"),
                       ("index_checks_freshness", "Index checklist freshness")):
        if key in meta:
            st.caption(f"{label}: {_display(meta[key])}")
    st.caption("Print the selected section using browser print. CSV exports contain the current table filter.")
    sections = view.get("sections", []) if isinstance(view, Mapping) else []
    mapped = {s.get("id"): s for s in sections if isinstance(s, Mapping)} if isinstance(sections, list) else {}
    tab_labels = [_display(mapped[sid].get("title", title)) if sid in mapped else title
                   for sid, title in zip(SECTION_IDS, SECTION_TITLES)]
    if phase2 is not None:
        tab_labels.append("Trader workbench")
    tabs = st.tabs(tab_labels)
    for sid, tab in zip(SECTION_IDS, tabs):
        with tab:
            if sid not in mapped:
                st.info("This staging section is unavailable.")
            else:
                _section(mapped[sid], section_id=sid, color=color)

    if phase2 is not None:
        with tabs[-1]:
            from .next_static import render_html

            st.caption("Same validated Phase 2 projection as the static dashboard. Interactive inputs stay in the browser component.")
            source = render_html({"meta": dict(meta), "sections": []}, phase2=phase2, include_manifest=False)
            if hasattr(st, "iframe"):
                st.iframe(source, height=950, alt="Phase 2 offline trader workbench")
            else:
                # The repository supports older Streamlit versions as well.
                from streamlit.components.v1 import html as component_html
                component_html(source, height=950, scrolling=True)


def live_document(snapshot_path: Path = SNAPSHOT) -> str:
    """Verify the staged HTML and pair identity before returning identical bytes."""
    from .phase2_snapshot import FILENAME, read_phase2
    from .staging_snapshot import read_staging_snapshot
    snapshot = read_staging_snapshot(snapshot_path)
    phase = read_phase2(snapshot_path.with_name(FILENAME), snapshot)
    target = snapshot_path.with_name("live-desk.html")
    if target.is_symlink() or not target.is_file() or target.stat().st_size > 8_000_000:
        raise ValueError("Live Desk staging artifact unavailable")
    with target.open("rb") as f:
        payload = f.read(8_000_001)
    if len(payload) > 8_000_000:
        raise ValueError("Live Desk staging artifact too large")
    document = payload.decode("utf-8")
    match = re.search(r'<script type="application/json" id="live-desk-data">(.+?)</script>', document)
    model = json.loads(match.group(1)) if match else {}
    if model.get("stage_sha") != snapshot["content_sha256"] or model.get("phase_sha") != phase["content_sha256"]:
        raise ValueError("Live Desk staging pair mismatch")
    from .live_desk_html import render_live_desk
    if render_live_desk(model) != document:
        raise ValueError("Live Desk staging HTML integrity mismatch")
    return document


def main() -> None:
    """Load only the fixed staging snapshot and allowlisted shared research."""
    st.set_page_config(page_title="Raking Live Desk · staging", layout="wide")
    # Apply only to the dedicated staging page, never to the production app.
    st.html("""<style>
      [data-testid="stAppViewContainer"], [data-testid="stMain"], [data-testid="stHeader"] {background:#0A101C!important;}
      [data-testid="stMainBlockContainer"] {max-width:100%;padding:0.5rem 0.5rem 1rem;}
      iframe[title="Owner-approved Live Desk D staging"] {height:calc(100dvh - 66px)!important;min-height:420px;border:0;}
    </style>""")
    try:
        document = live_document()
        if hasattr(st, "iframe"):
            st.iframe(document, height=920, alt="Owner-approved Live Desk D staging")
        else:
            from streamlit.components.v1 import html as component_html
            component_html(document, height=920, scrolling=True)
    except (OSError, ValueError, TypeError, KeyError):
        st.error("Live Desk staging artifact unavailable or mismatched; no live fallback.")
    try:
        from .next_dashboard_data import load_view

        view = load_view(SNAPSHOT, research_dir=RESEARCH)
    except Exception:
        # No private exception details and no alternate live data source.
        view = {"meta": {"status": "unavailable"}, "sections": []}
    phase = None
    try:
        from .phase2_snapshot import FILENAME, read_phase2
        from .staging_snapshot import read_staging_snapshot

        phase = read_phase2(SNAPSHOT.with_name(FILENAME), read_staging_snapshot(SNAPSHOT))
    except (OSError, ValueError, TypeError, KeyError):
        st.caption("Phase 2 staging projection unavailable or not paired; original staging views remain available.")
    with st.expander("Previous staging workbench and research", expanded=False):
        render_view(view, phase2=phase)
