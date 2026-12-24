"""Shared, read-only staging dashboard model. No raw stores or live hooks."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
import math
from pathlib import Path
import re
from typing import Any
from zoneinfo import ZoneInfo

from .operations_health import WATCHDOG_SECONDS
from .index_check_evidence import INDEXES, SIDES
from .paper_risk import daily_risk
from .paper_scorecards import build_scorecards
from .staging_snapshot import (CONTRACT_VERSION, StagingSnapshotError,
                               read_staging_for_display, source_freshness,
                               validate_staging_snapshot)

SECTIONS = (
    ("today", "Today", "Recorded market status and evidence, never a live order feed."),
    ("signals", "Signals", "Recorded paper signals, including blocked counterfactuals."),
    ("paper", "Paper Trades", "Modeled outcomes; no real executions."),
    ("strategies", "Strategies", "Scorecards by recorded strategy identity and grade."),
    ("swing", "Swing", "Recorded equity swing candidates; 10 shares modeled."),
    ("research", "Research", "Offline walk-forward and shadow studies, not recommendations."),
    ("system", "System", "Snapshot and recorded source health."),
)
MAX_RESEARCH_BYTES = 2_000_000
MAX_RESEARCH_ROWS = 5000
_OPTION_FILTERS = {
    "all", "ATM_OI<5", "ATM_OI>=5", "VIX>=13", "VIX_missing", "entry<=10:00",
    "entry>10:00", "grade=A", "grade=B", "grade=C", "nifty_trend_against",
    "nifty_trend_missing", "nifty_trend_with", "score>=60", "score>=65", "score>=70",
    "score>=75", "score>=80", "volume_x<1.5", "volume_x>=1.5",
}
_OPTION_FIELDS = (
    ("split", "Split", {"train", "heldout"}), ("visibility", "Cohort", {"unblocked-recorded", "blocked-counterfactual", "unknown"}),
    ("group", "Group", {"INDEX", "STOCK", "NIFTY", "BANKNIFTY", "SENSEX"}), ("filter", "Filter", _OPTION_FILTERS),
    ("slippage_per_side_pct", "Slippage / side %", None), ("closed", "Closed", None),
    ("priced_closed", "Priced closed", None), ("days", "Days", None),
    ("net_inr", "Modeled net INR", None), ("net_r_mean", "Mean net R", None),
    ("profit_factor", "PF", None), ("win_rate_pct", "Win %", None),
    ("drawdown_inr", "Drawdown INR", None), ("ci_low", "95% CI low (R)", None),
    ("ci_high", "95% CI high (R)", None),
    ("evidence", "Evidence", {"descriptive-insufficient", "not-positive-proven", "positive-evidence", "no-data"}),
)
_SWING_FIELDS = (
    ("split", "Split", {"train", "holdout"}),
    ("variant", "Variant", {"shadow_baseline_wide", "shadow_hold5", "shadow_liquidity25", "shadow_trend50"}),
    ("source_as_of", "Source through", "date"), ("slippage_pct_per_side", "Slippage / side %", None),
    ("eligible_signals", "Eligible", None), ("closed", "Closed", None),
    ("unresolved", "Unresolved", None), ("signal_days_closed", "Days closed", None),
    ("sample_status", "Sample", {"insufficient_data", "sufficient_data"}),
    ("verified_net_inr", "Verified net INR", None), ("gross_inr_after_slippage", "Gross after slippage INR", None),
    ("gross_mean_r_ci_low", "Gross CI low (R)", None), ("gross_mean_r_ci_high", "Gross CI high (R)", None),
    ("legacy_cost_proxy_inr", "Unverified cost proxy INR", None),
    ("promotion", "Promotion", {"shadow_only_no_verified_costs_or_universe"}),
)


_QUIET_FIELDS = (
    ("split", "Split", {"train", "heldout"}),
    ("index", "Index", {"NIFTY", "BANKNIFTY", "SENSEX"}),
    ("window", "Window", {"OR15", "OR30"}),
    ("threshold", "OR/ATR threshold", None),
    ("observed", "Observed days", None),
    ("full_session", "Complete sessions", None),
    ("or_atr_known", "Prior ATR known", None),
    ("below_threshold", "Below width", None),
    ("morning_known", "Morning known", None),
    ("price_break_days", "Price break days", None),
    ("ema_known", "EMA known", None),
    ("ema_break_days", "EMA-aligned break days", None),
    ("joint_known", "Joint known", None),
    ("passing_width", "Width passes (joint)", None),
    ("passing_width_price_break_days", "Width + price break", None),
    ("passing_width_ema_break_days", "Width + EMA break", None),
)


def _table(title, cols, rows):
    return {"title": title, "columns": list(cols), "rows": [list(row) for row in rows]}


def _metric(label, value, detail=None):
    out = {"label": label, "value": value}
    if detail is not None:
        out["detail"] = detail
    return out


def _safe_cell(text, choices):
    if text == "":
        return None
    if choices == "date":
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
    elif choices is not None:
        if text in choices:
            return text
    elif len(text) <= 40 and re.fullmatch(r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", text):
        value = float(text)
        if math.isfinite(value):
            return value
    raise ValueError("Invalid research cell")


def _read_research(directory, filename, title, fields):
    # Only named, typed aggregate columns. No arbitrary markdown or user text.
    path = directory / filename
    if path.is_symlink() or not path.is_file():
        raise ValueError("Research file unavailable")
    with path.open("rb") as handle:
        payload = handle.read(MAX_RESEARCH_BYTES + 1)
    if len(payload) > MAX_RESEARCH_BYTES:
        raise ValueError("Research file too large")
    reader = csv.DictReader(io.StringIO(payload.decode("utf-8")))
    if reader.fieldnames is None or len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise ValueError("Invalid research header")
    if not {item[0] for item in fields}.issubset(reader.fieldnames):
        raise ValueError("Missing research fields")
    rows = []
    for row in reader:
        if len(rows) >= MAX_RESEARCH_ROWS or None in row or any(v is None for v in row.values()):
            raise ValueError("Invalid research rows")
        rows.append([_safe_cell(row[key], choices) for key, _, choices in fields])
    return _table(title, [label for _, label, _ in fields], rows)


def _research(section, directory):
    section["notes"] += ["Frozen train Nov 16–Dec 10, 2026; held-out Dec 11 onward. Options use modeled charges and adverse slippage. Swing verified net costs unavailable; gross and legacy cost proxy are not verified net.",
                         "No shadow promotion; sample size and confidence intervals are shown where available.",
                         "Quiet-day price diagnostics are spot OHLC proxies, not complete scanner attempts or costed trades; archive coverage ends before holdout."]
    if directory is None:
        section["notes"].append("Research aggregates not supplied.")
        return
    for filename, title, fields in (
        ("weekly-options.csv", "Weekly walk-forward: options", _OPTION_FIELDS),
        ("weekly-swing.csv", "Weekly walk-forward: swing", _SWING_FIELDS),
        ("master-options.csv", "Parameter study: options", _OPTION_FIELDS),
        ("master-swing.csv", "Shadow variants: swing", _SWING_FIELDS),
        ("index-quiet-days.csv", "Index quiet-day spot-price diagnostics (not trades)", _QUIET_FIELDS),
    ):
        try:
            table = _read_research(Path(directory), filename, title, fields)
            duplicate = next((prior for prior in section["tables"] if prior["columns"] == table["columns"] and prior["rows"] == table["rows"]), None)
            if duplicate is None:
                section["tables"].append(table)
            else:
                section["notes"].append(f"{title}: identical to {duplicate['title']}; displayed once.")
        except (OSError, ValueError, UnicodeError, csv.Error):
            section["notes"].append(f"{title}: aggregate unavailable or invalid.")


def _scorecard_table(title, cards):
    fields = ("group", "cohort", "dimension_value", "closed", "priced_closed", "sample_status",
              "net_pnl", "expectancy_r", "profit_factor", "win_rate_pct", "max_drawdown")
    return _table(title, ("Group", "Cohort", "Recorded dimension", "Closed", "Priced closed",
                          "Sample status", "Modeled net INR", "Mean net R", "PF", "Win %", "Drawdown INR"),
                  [[row[k] for k in fields] for row in cards])


def build_view(snapshot: dict[str, Any] | None, *, now: datetime | None = None,
               research_dir: Path | str | None = None, status: str = "ok",
               reason: str | None = None) -> dict[str, Any]:
    """Return renderer-neutral, deterministic tables (null means unavailable)."""
    now = now or datetime.now(timezone.utc)
    sections = [{"id": sid, "title": title, "description": desc, "metrics": [], "tables": [],
                 "notes": [], "charts": []} for sid, title, desc in SECTIONS]
    tabs = {section["id"]: section for section in sections}
    meta = {"status": "unavailable", "reason": "staging_snapshot_invalid_or_missing",
            "freshness": "unavailable", "generated_at": None, "source_observed_at": None,
            "version": CONTRACT_VERSION, "operations_checked_at": None, "operations_freshness": "unavailable",
            "index_checks_observed_at": None, "index_checks_freshness": "unavailable"}
    view = {"meta": meta, "sections": sections}
    _research(tabs["research"], research_dir)
    try:
        validate_staging_snapshot(snapshot)
        if datetime.fromisoformat(snapshot["generated_at"]) > now:
            raise ValueError("Future snapshot")
        fresh = source_freshness(snapshot["source_observed_at"], now=now, force_stale=status == "stale" and reason == "previous_good_staging_fallback")
    except (ValueError, TypeError, OverflowError, RecursionError, StagingSnapshotError):
        for section in sections:
            section["notes"].append("Validated staging snapshot unavailable. No values inferred.")
        return view
    meta.update(status="ok", reason=("previous_good_staging_fallback" if reason == "previous_good_staging_fallback" else None),
                freshness=fresh, generated_at=snapshot["generated_at"], source_observed_at=snapshot["source_observed_at"])
    ledger, signals = snapshot["ledger"], snapshot["signals"]
    health = snapshot["health"]
    today, signal, paper, strategy, swing, system = (tabs[k] for k in ("today", "signals", "paper", "strategies", "swing", "system"))
    market_day = datetime.fromisoformat(snapshot["source_observed_at"]).astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat() if snapshot["source_observed_at"] else None
    market = {True: "Market closed (recorded)", False: "Market not closed (recorded)", None: "Unknown"}[health["market_closed"]]
    today["metrics"] = [_metric("Market status", market), _metric("Source freshness", fresh),
                        _metric("Source market date (IST)", market_day), _metric("Paper records", snapshot["counts"]["signals"])]
    ordered = sorted(ledger.values(), key=lambda r: (r["day"] or "", r["signal_time"] or "", r["id"]), reverse=True)
    daily = [r for r in ordered if market_day is not None and r["day"] == market_day]
    today["tables"].append(_table("Signals on source observation date", ("Group", "Cohort", "Symbol", "Side", "Grade", "Status"),
                                 [[r[k] for k in ("group", "cohort", "symbol", "side", "grade", "status")] for r in daily]))
    evidence = []
    for index in ("NIFTY", "BANKNIFTY", "SENSEX"):
        records = [r for r in daily if r["group"] == "INDEX" and r["symbol"] == index]
        if not records:
            evidence.append([index, None, None, "No recorded signal for observation date; signal-linked conditions unavailable."])
        for row in records:
            cond = signals[row["id"]]["conditions"]
            if not cond:
                evidence.append([index, row["cohort"], None, "Recorded condition evidence unavailable."])
            for item in cond:
                evidence.append([index, row["cohort"], item["name"], item["status"]])
    today["tables"].append(_table("Index recorded conditions (not scan-attempt logs)", ("Index", "Cohort", "Condition", "Evidence"), evidence))
    recorded_checks = snapshot["index_checks"]
    latest_rows = []
    checks_freshness = "unavailable"
    observed_at = checked_at = None
    if recorded_checks is not None:
        observed_at = recorded_checks["observed_at"]
        checked_at = recorded_checks["checked_at"]
        checks_freshness = source_freshness(observed_at, now=now,
            force_stale=status == "stale" and reason == "previous_good_staging_fallback")
    meta.update(index_checks_observed_at=observed_at, index_checks_freshness=checks_freshness)
    today["metrics"].append(_metric("Index checks freshness", checks_freshness, observed_at))
    for index in INDEXES:
        item = recorded_checks["indexes"][index] if recorded_checks else None
        for side in SIDES:
            conditions = item["sides"][side] if item else []
            if not conditions:
                latest_rows.append([index, side, None, "Unknown", None, None,
                                    item["bar_time_ist"] if item else None, observed_at, checked_at])
            for condition in conditions:
                latest_rows.append([index, side, condition["name"], "Met" if condition["met"] else "Not met",
                                    condition["measured_atr"], condition["threshold_atr"],
                                    item["bar_time_ist"], observed_at, checked_at])
    today["tables"].append(_table("Latest recorded index checklist (not full attempt history)",
        ("Index", "Side", "Condition", "Recorded evidence", "Measured ATR ratio", "Threshold ATR ratio",
         "Bar time IST", "Observed UTC", "Checked UTC"), latest_rows))
    today["notes"].append("Checklist evidence describes only the recorded scan; missing checks and no recorded signal do not establish no opportunities. A later status check may retain older observations.")
    risk = daily_risk(ledger, market_day)
    today["tables"].append(_table("Daily paper risk (display only)", ("Cohort", "Coverage", "Closed", "Missing net", "Modeled daily net INR", "Modeled daily loss INR"),
                                  [[r.get(k) for k in ("label", "coverage", "closed_on_day", "closed_missing_net", "modeled_daily_net", "modeled_daily_loss")] for r in risk["cohorts"]]))
    signal_rows = []
    for row in ordered:
        s = signals[row["id"]]
        signal_rows.append([row["group"], row["cohort"], s["timestamp"], s["symbol"], s["side"],
                            s["grade"], s["score"], s["recorded_status"], "; ".join(s["reasons"]),
                            "; ".join(s["supporting_notes"]), "; ".join(s["adverse_notes"]), s["block_reason"], s["strategy_id"], s["option_contract"], s["option_entry"],
                            s["option_stop"], ", ".join(str(x) for x in s["option_targets"])])
    signal["tables"].append(_table("Recorded signals", ("Group", "Cohort", "Timestamp", "Symbol", "Side", "Grade", "Score",
                                  "Status", "Reasons", "Supporting evidence", "Adverse evidence", "Block reason", "Strategy ID", "Option contract", "Option entry", "Option stop", "Option targets"), signal_rows))
    signal["notes"].append("Blocked records are counterfactual; unblocked does not establish delivery or execution.")
    paper["metrics"] = [_metric(label, snapshot["counts"][key]) for key, label in (
        ("open", "Open"), ("closed", "Closed"), ("pending", "Pending"), ("with_net", "Closed with modeled net"))]
    paper["tables"].append(_table("Separate cohort totals", ("Group", "Cohort", "Model", "Closed", "Priced closed", "Missing closed", "Complete modeled net INR"),
                                  [[r[k] for k in ("group", "cohort", "model", "closed", "priced_closed", "missing_closed", "net_pnl")] for r in snapshot["reconciliation"]]))
    fields = ("group", "cohort", "symbol", "side", "day", "status", "quantity", "entry", "exit", "exit_day",
              "exit_time", "gross_pnl", "fees", "slippage", "net_pnl", "net_r", "cost_coverage", "missing_reason")
    paper["tables"].append(_table("Paper ledger", ("Group", "Cohort", "Symbol", "Side", "Signal day", "Status", "Quantity", "Entry", "Exit",
                                  "Exit day", "Exit time", "Gross INR", "Fees INR", "Slippage INR", "Modeled net INR", "Net R", "Cost coverage", "Missing reason"),
                                  [[r[k] for k in fields] for r in ordered]))
    for card in build_scorecards(ledger):
        if card["equity_curve"]:
            paper["charts"].append({"title": f"{card['group']} / {card['cohort']} modeled cumulative net INR",
                                    "points": [{"label": p["closed_at"], "value": p["cumulative_net_pnl"]} for p in card["equity_curve"]]})
            paper["charts"].append({"title": f"{card['group']} / {card['cohort']} realized drawdown INR",
                                    "points": [{"label": p["closed_at"], "value": p["drawdown"]} for p in card["equity_curve"]]})
    paper["notes"].append("Equity curves require complete ordered results and at least 20 closures; no pooling of cohorts. Null net is unavailable.")
    for dimension in ("strategy", "grade"):
        strategy["tables"].append(_scorecard_table(f"By {dimension}", build_scorecards(ledger, dimension=dimension)))
    strategy["notes"] += ["Insufficient data when fewer than 20 closed. Unknown strategy IDs are not inferred from setup names.",
                          "Confidence intervals for offline studies are in Research; ledger scorecards do not estimate a CI."]
    swing_rows = []
    for r in ordered:
        if r["group"] == "SWING":
            s = signals[r["id"]]
            swing_rows.append([r["group"], r["cohort"], r["symbol"], r["day"], r["status"], s["rsi2"], s["grade"], r["quantity"], r["entry"], r["exit"], r["gross_pnl"], r["net_pnl"]])
    swing["tables"].append(_table("Recorded swing candidates", ("Group", "Cohort", "Symbol", "Day", "Status", "Recorded RSI2", "Grade", "Quantity", "Entry", "Exit", "Gross INR", "Verified net INR"), swing_rows))
    swing["tables"].append(_table("Recorded RSI2 below 2 (rounded source; not alert evidence)",
                                 swing["tables"][0]["columns"], [r for r in swing_rows if r[5] is not None and r[5] < 2]))
    swing["notes"].append("Strong threshold RSI2 < 2; rounded stored RSI2 is not delivery evidence. Verified equity cost records unavailable.")
    system["metrics"] = [_metric("Contract version", meta["version"]), _metric("Last scan", health["last_scan_at"]),
                         _metric("Health reported", health["reported_at"]), _metric("Source freshness", fresh),
                         _metric("Generated at", meta["generated_at"]), _metric("Source observed at", meta["source_observed_at"])]
    system["tables"].append(_table("Source health", ("Source", "Status", "Last recorded check", "Last good check", "Fallback"),
                                   [[name, r["status"], r["last_recorded_check"], r["last_good_check"], "Yes" if r["stale_fallback"] else "No"] for name, r in sorted(health["sources"].items())]))
    system["tables"].append(_table("Component health", ("Component", "Status"), sorted(health["components"].items())))
    operations = snapshot["operations"]
    if operations is None:
        for section in (today, system):
            section["metrics"].append(_metric("Operations check", "Unavailable"))
        system["notes"].append("No validated operations health or workflow run history was supplied.")
    else:
        checked = operations["checked_at"]
        age = (now - datetime.fromisoformat(checked)).total_seconds()
        ops_freshness = "current" if 0 <= age <= WATCHDOG_SECONDS else "stale"
        meta.update(operations_checked_at=checked, operations_freshness=ops_freshness)
        scan = operations["scan"]
        recorded = scan["status"].replace("_", " ")
        display = f"{recorded} (recorded; {ops_freshness})"
        for section in (today, system):
            section["metrics"].append(_metric("Operations check", display, checked))
        system["metrics"] += [_metric("Operations market state (recorded)", operations["market_state"]),
                              _metric("Operations last scan", scan["last_scan_at"]),
                              _metric("Scan age at operations check (seconds)", scan["age_seconds"])]
        system["tables"].append(_table("Recorded workflow runs (as of operations check)",
                                       ("Workflow", "Status", "Conclusion", "Created at", "Updated at"),
                                       [[name, r["status"], r["conclusion"], r["created_at"], r["updated_at"]]
                                        for name, r in sorted(operations["runs"].items())]))
        system["notes"].append("Operations status is historical telemetry, not a live health guarantee. No alerts or restarts are performed.")
    for section in sections:
        if not ledger:
            section["notes"].append("No paper records in snapshot; this is not proof of no scan opportunities.")
        if fresh != "current":
            section["notes"].append("Source freshness is not current; recorded values are historical.")
    return view


def load_view(snapshot_path: Path | str, *, now: datetime | None = None,
              research_dir: Path | str | None = None) -> dict[str, Any]:
    """Load via strict staging reader; missing or invalid staging never falls back to raw stores."""
    now = now or datetime.now(timezone.utc)
    result = read_staging_for_display(Path(snapshot_path), now=now)
    return build_view(result["snapshot"], now=now, research_dir=research_dir,
                      status=result["status"], reason=result["reason"])
