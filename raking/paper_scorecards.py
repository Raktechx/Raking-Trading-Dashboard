"""Pure WP-D3 paper-ledger aggregation for future staging renderers.

No network, prices, fees, fills or strategy identities are inferred here.
Financial results inherit the ledger's paper model; unblocked recorded,
blocked counterfactual and unknown cohorts never share one total.
"""
from __future__ import annotations

from datetime import date, datetime, time
import math
from collections import defaultdict
from typing import Any, Iterable, Mapping, Literal
from zoneinfo import ZoneInfo

Period = Literal["all", "daily", "weekly", "monthly"]
Dimension = Literal["overall", "strategy", "grade"]
MIN_CLOSED = 20
IST = ZoneInfo("Asia/Kolkata")
GROUPS = frozenset({"INDEX", "STOCK", "SWING", "UNKNOWN"})
COHORTS = frozenset({"unblocked-recorded", "blocked-counterfactual", "unknown"})
MODELS = frozenset({"option-paper-0.5pct-per-side", "equity-unverified-costs"})
OPTION_NET_BASIS = "modeled_same_session_option_premium"


def _label(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _enum(value: Any, permitted: frozenset[str]) -> str | None:
    return value if isinstance(value, str) and value in permitted else None


def _finite(value: Any) -> float | None:
    if type(value) not in (int, float):
        return None
    try:
        if math.isfinite(value):
            return float(value)
    except (OverflowError, ValueError):
        pass
    return None


def _sum(values: Iterable[float]) -> float | None:
    try:
        result = math.fsum(values)
        return result if math.isfinite(result) else None
    except (OverflowError, ValueError):
        return None


def _ratio(numerator: float, denominator: float) -> float | None:
    if denominator == 0:
        return None
    value = numerator / denominator
    return value if math.isfinite(value) else None


def _date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = date.fromisoformat(value)
        return parsed if parsed.isoformat() == value else None
    except ValueError:
        return None


def _close_timestamp(row: Mapping[str, Any]) -> datetime | None:
    """D1 exit dates and HH:MM times are recorded IST; absent time stays absent."""
    day = _date(row.get("exit_day"))
    raw = row.get("exit_time")
    if day is None or not isinstance(raw, str) or len(raw) != 5:
        return None
    try:
        parsed = time.fromisoformat(raw)
        if parsed.tzinfo is not None or parsed.strftime("%H:%M") != raw:
            return None
        return datetime.combine(day, parsed, tzinfo=IST)
    except ValueError:
        return None


def _period(row: Mapping[str, Any], period: Period) -> tuple[str | None, str]:
    if period == "all":
        return "all", "all"
    if row.get("status") == "OPEN":
        return None, "open"
    if row.get("status") == "PENDING":
        return None, "pending"
    if row.get("status") != "CLOSED":
        return None, "unknown-status"
    day = _date(row.get("exit_day"))
    if day is None:
        return None, "undated-close"
    if period == "daily":
        return day.isoformat(), "dated-close"
    if period == "weekly":
        year, week, _ = day.isocalendar()
        return f"{year:04d}-W{week:02d}", "dated-close"
    return day.strftime("%Y-%m"), "dated-close"


def _ordered_results(
    closed: list[Mapping[str, Any]], pnl: list[float]
) -> tuple[list[dict[str, Any]] | None, float | None, int | None, int | None, str | None]:
    """Realized timestamp-bucket curve; simultaneous mixed signs have no streak."""
    buckets: dict[datetime, list[float]] = defaultdict(list)
    for row, value in zip(closed, pnl):
        stamp = _close_timestamp(row)
        if stamp is None:
            return None, None, None, None, "missing_close_timestamp"
        buckets[stamp].append(value)
    curve = []
    realized = peak = max_drawdown = 0.0
    win = loss = max_win = max_loss = 0
    streak_ambiguous = False
    for stamp, values in sorted(buckets.items()):
        net = _sum(values)
        if net is None:
            return None, None, None, None, "numeric_overflow"
        realized = _sum((realized, net))
        if realized is None:
            return None, None, None, None, "numeric_overflow"
        peak = max(peak, realized)
        dd = _sum((peak, -realized))
        if dd is None:
            return None, None, None, None, "numeric_overflow"
        max_drawdown = max(max_drawdown, dd)
        curve.append({"closed_at": stamp.isoformat(), "trades": len(values),
                      "net_pnl": net, "cumulative_net_pnl": realized,
                      "drawdown": dd})
        signs = {1 if v > 0 else -1 if v < 0 else 0 for v in values}
        if len(signs) != 1:
            # No stable intra-minute sequence is known. Sorting by id or
            # assuming all winning trades precede losing trades invents it.
            streak_ambiguous = True
            continue
        sign = next(iter(signs))
        if sign == 1:
            win += len(values)
            loss = 0
        elif sign == -1:
            loss += len(values)
            win = 0
        else:
            win = loss = 0
        max_win, max_loss = max(max_win, win), max(max_loss, loss)
    return (curve, max_drawdown, None if streak_ambiguous else max_win,
            None if streak_ambiguous else max_loss,
            "simultaneous_mixed_outcomes" if streak_ambiguous else None)


def _scorecard(rows: list[Mapping[str, Any]], group: str | None, cohort: str | None,
               model: str | None) -> dict[str, Any]:
    closed = [r for r in rows if r.get("status") == "CLOSED"]
    open_count = sum(r.get("status") == "OPEN" for r in rows)
    pending_count = sum(r.get("status") == "PENDING" for r in rows)
    unknown = len(rows) - len(closed) - open_count - pending_count
    known_basis = (group in {"INDEX", "STOCK"} and
                   cohort in {"unblocked-recorded", "blocked-counterfactual"} and
                   model == "option-paper-0.5pct-per-side")
    def priced_value(r: Mapping[str, Any], field: str) -> float | None:
        if (not known_basis or r.get("cost_coverage") != "FULL"
                or r.get("net_basis") != OPTION_NET_BASIS):
            return None
        gross, fees, slip, net = (_finite(r.get(k)) for k in ("gross_pnl", "fees", "slippage", "net_pnl"))
        if any(v is None for v in (gross, fees, slip, net)):
            return None
        assert gross is not None and fees is not None and slip is not None and net is not None
        if fees < 0 or slip < 0 or not math.isclose(gross - fees - slip, net, rel_tol=1e-9, abs_tol=1e-7):
            return None
        return _finite(r.get(field))
    pnl = [priced_value(r, "net_pnl") for r in closed]
    net_r = [priced_value(r, "net_r") if pv is not None else None for r, pv in zip(closed, pnl)]
    priced = [value for value in pnl if value is not None]
    priced_r = [value for value in net_r if value is not None]
    n = len(closed)
    complete = bool(n and len(priced) == n and not unknown and known_basis)
    complete_r = complete and len(priced_r) == n
    total = _sum(priced) if complete else None
    total_r = _sum(priced_r) if complete_r and total is not None else None
    r_versions = sorted({_label(r.get("rules_version")) for r in rows} - {None})
    close_count_timed = sum(_close_timestamp(r) is not None for r in closed)
    out: dict[str, Any] = {
        "records": len(rows),
        "open": open_count,
        "pending": pending_count,
        "closed": n,
        "unknown_status": unknown,
        "priced_closed": len(priced),
        "unpriced_closed": n - len(priced),
        "priced_r_closed": len(priced_r),
        "timed_closed": close_count_timed,
        "rules_versions": r_versions,
        "unknown_rules_version": sum(_label(r.get("rules_version")) is None for r in rows),
        "coverage_complete": total is not None,
        "net_r_coverage_complete": total_r is not None,
        "net_pnl": total,
        "net_r": total_r,
        "net_basis": OPTION_NET_BASIS if known_basis else None,
        "sample_status": "insufficient_data" if n < MIN_CLOSED else (
            "complete_modeled_paper" if total is not None else "incomplete_data"
        ),
        "net_unavailable_reason": (
            None if total is not None else
            "no_closed_records" if not n else
            "unknown_or_unsupported_model_cohort" if not known_basis else
            "unknown_record_status" if unknown else
            "incomplete_pricing" if len(priced) < n else
            "numeric_overflow"
        ),
        "expectancy": None,
        "expectancy_r": None,
        "profit_factor": None,
        "profit_factor_unavailable_reason": None,
        "win_rate_pct": None,
        "max_drawdown": None,
        "max_win_streak": None,
        "max_loss_streak": None,
        "equity_curve": None,
        "ordering_unavailable_reason": None,
        "streak_unavailable_reason": None,
    }
    if n < MIN_CLOSED:
        out["ordering_unavailable_reason"] = "insufficient_data"
        out["streak_unavailable_reason"] = "insufficient_data"
        out["profit_factor_unavailable_reason"] = "insufficient_data"
        return out
    if total is None:
        out["ordering_unavailable_reason"] = "incomplete_pricing_or_basis"
        out["streak_unavailable_reason"] = "incomplete_pricing_or_basis"
        out["profit_factor_unavailable_reason"] = "incomplete_pricing_or_basis"
        return out
    out["expectancy"] = total / n
    out["expectancy_r"] = total_r / n if total_r is not None else None
    out["win_rate_pct"] = sum(v > 0 for v in priced) / n * 100
    gains = _sum(v for v in priced if v > 0)
    losses = _sum(-v for v in priced if v < 0)
    if losses == 0:
        out["profit_factor_unavailable_reason"] = "no_losing_trades"
    elif gains is None or losses is None:
        out["profit_factor_unavailable_reason"] = "numeric_overflow"
    else:
        out["profit_factor"] = _ratio(gains, losses)
        if out["profit_factor"] is None:
            out["profit_factor_unavailable_reason"] = "numeric_overflow"
    curve, drawdown, longest_win, longest_loss, reason = _ordered_results(closed, priced)
    out.update(equity_curve=curve, max_drawdown=drawdown,
               max_win_streak=longest_win, max_loss_streak=longest_loss)
    if curve is None:
        out["ordering_unavailable_reason"] = reason
    out["streak_unavailable_reason"] = reason
    return out


def build_scorecards(
    records: Mapping[str, Mapping[str, Any]] | Iterable[Mapping[str, Any]],
    *,
    period: Period = "all",
    dimension: Dimension = "overall",
) -> list[dict[str, Any]]:
    """Build deterministic scorecards without mixing asset/group/cohort/model.

    Closed financial results are attributed to exit date (daily, ISO week,
    or calendar month). Open, pending, unknown status and missing-close-date rows
    are explicit undated buckets; they never silently disappear. The 'all'
    period includes every status. Totals require complete modeled pricing;
    expectancy, PF, win rate, drawdown and streak require >=20 closed.
    """
    if period not in {"all", "daily", "weekly", "monthly"}:
        raise ValueError("unknown scorecard period")
    if dimension not in {"overall", "strategy", "grade"}:
        raise ValueError("unknown scorecard dimension")
    source = records.values() if isinstance(records, Mapping) else records
    buckets: dict[tuple, list[Mapping[str, Any]]] = defaultdict(list)
    seen: set[str] = set()
    for row in source:
        if not isinstance(row, Mapping):
            raise ValueError("invalid paper ledger record")
        record_id = _label(row.get("id"))
        if record_id is None or record_id in seen:
            raise ValueError("missing or duplicate paper ledger id")
        seen.add(record_id)
        group = _enum(row.get("group"), GROUPS)
        cohort = _enum(row.get("cohort"), COHORTS) or "unknown"
        model = _enum(row.get("model"), MODELS)
        key, period_status = _period(row, period)
        value = (_label(row.get("strategy_id")) if dimension == "strategy" else
                 _enum(row.get("grade"), frozenset({"A", "B", "C"})) if dimension == "grade" else None)
        buckets[group, cohort, model, key, period_status, value].append(row)
    results = []
    for (group, cohort, model, key, period_status, value), rows in sorted(
        buckets.items(), key=lambda item: tuple("" if v is None else v for v in item[0])
    ):
        results.append({
            "group": group, "cohort": cohort, "model": model,
            "period_type": period, "period": key, "period_status": period_status,
            "dimension": dimension, "dimension_value": value,
            **_scorecard(rows, group, cohort, model),
        })
    return results
