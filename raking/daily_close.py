"""Pure, simple Telegram market-close paper-data report; no transport or state."""
from __future__ import annotations

from collections import Counter
from datetime import date
import math
from typing import Any, Mapping

from .paper_ledger import build_paper_ledger
from .paper_risk import daily_risk

# Only fixed labels are emitted, never arbitrary source text, identifiers,
# exception messages, URLs or potentially credential-bearing block reasons.
_REASON_PREFIXES = (
    ("narrow opening range", "narrow opening range"),
    ("against nifty trend", "against Nifty trend"),
    ("weak vs nifty", "weak vs Nifty"),
    ("already ran", "prior-day move"),
    ("stretched", "stretch filter"),
    ("too volatile", "volatility filter"),
    ("nifty has broken its opening range", "Nifty opening range"),
    ("after ", "time filter"),
    ("chasing", "wide stop"),
    ("sl too tight", "tight stop"),
    ("not top grade", "grade filter"),
    ("grade ", "grade filter"),
    ("quality could not be checked", "quality unavailable"),
    ("late move", "late move"),
    ("daily loss limit hit", "recorded risk filter"),
)
_CLOSED = ("TP", "SL", "TIME")


def _date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return day if day.isoformat() == value else None


def _num(value: Any) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _reason(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return "reason unavailable"
    lowered = value.strip().lower()
    for prefix, label in _REASON_PREFIXES:
        if lowered.startswith(prefix):
            return label
    if "trades already open" in lowered:
        return "recorded risk filter"
    if lowered.startswith("stock ") and " off in settings" in lowered:
        return "side filter"
    return "other recorded filter"


def _known_today(options: Mapping[str, Any], today: date) -> tuple[list[Mapping[str, Any]], int]:
    known, undated = [], 0
    for row in options.values():
        if not isinstance(row, Mapping) or _date(row.get("day")) is None:
            undated += 1
        elif row["day"] == today.isoformat():
            known.append(row)
    return known, undated


def _risk_rows(options: Mapping[str, Any] | None, swing: Mapping[str, Any] | None, day: str) -> dict[str, dict]:
    """Project each source independently to avoid mixing incomplete data."""
    values = {}
    try:
        ledger = build_paper_ledger(options) if options is not None else None
    except Exception:
        ledger = None
    try:
        values.update({r["cohort"]: r for r in daily_risk(ledger, day)["cohorts"]})
    except Exception:
        pass
    if swing is not None:
        try:
            equity = daily_risk(build_paper_ledger({}, swing), day,
                                options_available=False, equity_available=True)
            values.update({r["cohort"]: r for r in equity["cohorts"] if r["cohort"].startswith("equity")})
        except Exception:
            pass
    return values


def _money(value: Any) -> str:
    return f"₹{float(value):+,.2f}" if _num(value) else "unavailable"


def _coverage(risk: Mapping[str, Any] | None) -> str:
    if not risk or not risk.get("source_available"):
        return "closure coverage unavailable"
    return (f"{risk['closed_on_day']} dated closures, {risk['closed_with_net']} with modeled net, "
            f"{risk['closed_missing_net']} missing net, {risk['closed_missing_exit_date']} undated, "
            f"{risk['unknown_status_possible_exit']} unknown outcome")


def _unknown_closures(risk: Mapping[str, Any] | None) -> bool:
    return not risk or not risk.get("source_available") or any(
        risk.get(k) for k in ("closed_on_day", "closed_missing_exit_date", "unknown_status_possible_exit")
    )


def format_daily_close(
    options: Mapping[str, Any] | None,
    market_date: str,
    *,
    swing: Mapping[str, Any] | None = None,
    all_options_supplied: bool = True,
) -> str:
    """Known recorded counts and complete dated modeled net, not executions.

    If only the legacy unblocked subset is supplied, never infer blocked
    or full-source counts from it. Invalid sources retain known counts
    but cannot establish monetary totals.
    """
    day = _date(market_date)
    if day is None:
        return "MARKET CLOSE REPORT\nRecorded data unavailable (invalid report date)."
    lines = [f"MARKET CLOSE REPORT · {day.isoformat()}", "Paper records only, not confirmed fills."]
    if not isinstance(options, Mapping):
        lines += ["Option signals: unavailable", "Unblocked modeled net: unavailable",
                  "Blocked counterfactual: unavailable"]
        values = _risk_rows(None, swing, day.isoformat())
    else:
        rows, undated = _known_today(options, day)
        unblocked = [r for r in rows if r.get("blocked") is None or r.get("blocked") is False]
        blocked = [r for r in rows if r.get("blocked") is True]
        unknown = len(rows) - len(unblocked) - len(blocked)
        if all_options_supplied:
            lines.append(f"Recorded option signals: {len(rows)} known ({len(unblocked)} unblocked, "
                         f"{len(blocked)} blocked, {unknown} unknown classification).")
            if undated:
                lines.append(f"Undated/invalid option records outside count: {undated}.")
            reasons = Counter(_reason(r.get("block_reason")) for r in blocked)
            lines.append("Blocked reasons: " + (", ".join(f"{k}: {v}" for k, v in sorted(reasons.items()))
                                                 if reasons else "none among dated records"))
        else:
            lines.append(f"Known legacy unblocked signals: {len(unblocked)}; all-signal/blocked counts unavailable.")
            if undated:
                lines.append(f"Undated/invalid subset records outside count: {undated}.")
        values = _risk_rows(options, swing, day.isoformat())
        unblocked_risk = values.get("options-unblocked")
        blocked_risk = values.get("options-blocked")
        unknown_outcomes = _unknown_closures(values.get("unknown"))
        for label, risk in (("Unblocked modeled net", unblocked_risk),
                            ("Blocked counterfactual modeled net", blocked_risk)):
            if label.startswith("Blocked") and not all_options_supplied:
                lines.append(f"{label}: unavailable (blocked source not supplied).")
                continue
            net = risk.get("modeled_daily_net") if risk and not undated and not unknown_outcomes else None
            lines.append(f"{label}: {_money(net)} ({_coverage(risk)}).")
        # Keep recorded R descriptive, never an implied net or actual fill.
        recorded = [r for r in unblocked if r.get("result") in _CLOSED]
        if recorded and not undated and all(_num(r.get("r")) for r in recorded):
            try:
                total = math.fsum(r["r"] for r in recorded)
                if math.isfinite(total):
                    lines.append(f"Recorded R (not net P&L): {total:+.1f}R.")
            except OverflowError:
                pass

    equity = values.get("equity-unblocked")
    if equity and equity.get("source_available"):
        lines.append(f"Swing equity: {equity['records_on_day']} dated unblocked records; "
                     f"{equity['closed_on_day']} dated closures. Net unavailable (equity costs unverified).")
        if equity["records_missing_date"] or equity["closed_missing_exit_date"] or equity["unknown_status_possible_exit"]:
            lines.append("Swing date/outcome coverage incomplete.")
    else:
        lines.append("Swing equity records unavailable; net unavailable.")
    return "\n".join(lines)
