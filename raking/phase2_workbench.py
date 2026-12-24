"""Staging-only paper signal inspection and modeled long-option expiry payoff."""
from __future__ import annotations

from datetime import date
from html import escape
from math import isfinite
from typing import Any, Mapping

from .costs import opt_charges
from .staging_snapshot import validate_staging_snapshot


def _net(premium: float, intrinsic: float, lot: int, expiry: date, symbol: str) -> float:
    """Hypothetical sale at intrinsic less modeled 0.5% adverse slippage and fees."""
    paid, received = premium * 1.005, intrinsic * .995
    return (received - paid) * lot - opt_charges(paid, received, lot, expiry, symbol=symbol)


def _payoff(signal: Mapping[str, Any]) -> dict[str, Any]:
    empty = {"status": "unavailable", "reason": "missing_option_contract_inputs", "gross_break_even": None,
             "net_break_even": None, "max_loss_premium": None, "modeled_zero_exit_loss": None,
             "points": [], "current_mark": None, "current_payoff": None,
             "basis": "Expiry intrinsic; modeled sale-at-intrinsic excludes exercise/settlement-specific tax and is not a fill."}
    if signal["instrument_kind"] != "option":
        return {**empty, "reason": "equity_not_option"}
    strike, premium, lot, expiry = (signal[k] for k in ("option_strike", "option_entry", "lot_size", "option_expiry"))
    if premium is not None and lot is not None:
        empty["max_loss_premium"] = premium * lot
    if None in (strike, premium, lot, expiry) or strike <= 0 or premium <= 0:
        return empty
    side = signal["side"]
    gross_be = strike + premium if side == "CE" else strike - premium
    empty["gross_break_even"] = gross_be if gross_be >= 0 else None
    try:
        when = date.fromisoformat(expiry)
        loss = -_net(premium, 0, lot, when, signal["symbol"])
        slope = _net(premium, 1, lot, when, signal["symbol"]) + loss
        if not isfinite(loss) or not isfinite(slope) or slope <= 0:
            raise ValueError("invalid payoff model")
        needed = loss / slope
        net_be = strike + needed if side == "CE" else strike - needed
        # Include strike and attainable break-even; show both sides of each kink.
        span = max(premium * 2, strike * .025, needed * 1.2)
        lo, hi = max(0., strike - span), strike + span
        # Both curves are piecewise affine; endpoints and strike are exact
        # vertices. Break-even points annotate the same lines without dense
        # redundant samples (keeps phone/offline payload bounded).
        levels = {lo, hi, float(strike)}
        levels |= {v for v in (gross_be, net_be) if lo <= v <= hi}
        points = []
        for s in sorted(levels):
            intrinsic = max(0., s - strike if side == "CE" else strike - s)
            points.append({"underlying": s, "gross": (intrinsic-premium)*lot,
                           "net": _net(premium, intrinsic, lot, when, signal["symbol"])})
        return {**empty, "status": "modeled", "reason": None, "net_break_even": net_be if net_be >= 0 else None,
                "modeled_zero_exit_loss": loss, "points": points}
    except (ValueError, TypeError, OverflowError, ZeroDivisionError):
        return {**empty, "reason": "expiry_closing_cost_model_unavailable"}


def _multiples(entry: float | None, stop: float | None, targets: list[float], direction: int) -> list[float | None]:
    if entry is None or stop is None or (entry-stop)*direction <= 0:
        return [None for _ in targets]
    risk = abs(entry-stop)
    return [(t-entry)*direction/risk if (t-entry)*direction > 0 else None for t in targets]


def build_workbench(snapshot: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Project validated public records into detail panels, with no inferred delivery or mark."""
    validate_staging_snapshot(snapshot)
    output: dict[str, dict[str, Any]] = {}
    for key, s in snapshot["signals"].items():
        row = snapshot["ledger"][key]
        blocked = s["blocked"]
        timeline = [{"event": "signal recorded", "timestamp": s["timestamp"], "detail": s["timestamp_precision"]},
                    {"event": "blocked" if blocked is True else "not recorded as blocked" if blocked is False else "block status unavailable",
                     "timestamp": None, "detail": s["block_reason"]},
                    {"event": "alert delivery unavailable", "timestamp": None, "detail": None}]
        if row["status"] == "CLOSED":
            timestamp = None
            if row["exit_day"]:
                timestamp = row["exit_day"] + ("T"+row["exit_time"]+"+05:30" if row["exit_time"] else "")
            timeline.append({"event": "paper exit recorded", "timestamp": timestamp, "detail": s["recorded_result"]})
        direction = -1 if s["side"] == "PE" else 1
        payoff = _payoff(s)
        move = None
        if payoff["net_break_even"] is not None and s["entry"] is not None:
            move = (payoff["net_break_even"] - s["entry"])*direction
        output[key] = {
            "id": key, "symbol": s["symbol"], "side": s["side"], "instrument_kind": s["instrument_kind"],
            "timestamp": s["timestamp"], "strategy_id": s["strategy_id"], "strategy_name": s["strategy_name"],
            "rules_version": s["rules_version"], "setup": s["setup"], "grade": s["grade"], "score": s["score"],
            "reasons": s["reasons"], "supporting_notes": s["supporting_notes"], "adverse_notes": s["adverse_notes"],
            "conditions": [{**condition, "value": None, "threshold": None} for condition in s["conditions"]],
            "condition_evidence_available": s["condition_evidence_available"], "numeric_score_breakdown": None,
            "price_levels": {"basis": s["price_basis"], "entry": s["entry"], "stop": s["stop"], "targets": s["targets"],
                             "target_r": _multiples(s["entry"], s["stop"], s["targets"], direction)},
            "contract": {"name": s["option_contract"], "strike": s["option_strike"], "expiry": s["option_expiry"],
                         "premium": s["option_entry"], "stop": s["option_stop"], "targets": s["option_targets"],
                         "target_r": _multiples(s["option_entry"], s["option_stop"], s["option_targets"], 1),
                         "lot_size": s["lot_size"], "lot_value": payoff["max_loss_premium"],
                         "max_loss_premium": payoff["max_loss_premium"]},
            "recorded_cost_estimate": s["cost_estimate"], "recorded_cost_basis": s["cost_basis"],
            "recorded_cost_unavailable_reason": s["cost_unavailable_reason"],
            "modeled_realized_fees": row["fees"], "modeled_realized_slippage": row["slippage"],
            "modeled_realized_net": row["net_pnl"], "payoff": payoff,
            "net_expiry_move_from_recorded_underlying": move, "timeline": timeline,
        }
    return output


def payoff_svg(payoff: Mapping[str, Any], *, width: int = 600, height: int = 260) -> str:
    """Render numeric payoff points as standalone escaped inline SVG without script or links."""
    if type(width) is not int or type(height) is not int or not 160 <= width <= 1600 or not 120 <= height <= 900:
        raise ValueError("invalid SVG dimensions")
    points = payoff.get("points", [])
    values = [(p.get("underlying"), p.get("gross"), p.get("net")) for p in points]
    if not values or any(type(v) not in (int, float) or not isfinite(v) for row in values for v in row):
        return '<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Payoff unavailable" viewBox="0 0 600 100"><text x="12" y="50" fill="currentColor">Payoff unavailable</text></svg>'
    xmin, xmax = min(p[0] for p in values), max(p[0] for p in values)
    ymin, ymax = min(0., *(min(p[1:]) for p in values)), max(0., *(max(p[1:]) for p in values))
    x = lambda n: 52 + (n-xmin)/(xmax-xmin or 1)*(width-72)
    y = lambda n: 16 + (ymax-n)/(ymax-ymin or 1)*(height-56)
    path = lambda i: " ".join(f"{x(p[0]):.2f},{y(p[i]):.2f}" for p in values)
    be = payoff.get("net_break_even")
    line = ""
    if type(be) in (float, int) and isfinite(be) and xmin <= be <= xmax:
        line = f'<path d="M{x(be):.2f} 16 V{height-40}" stroke="currentColor" stroke-dasharray="3 4" fill="none"/>'
    label = escape(f"Underlying {xmin:.2f} to {xmax:.2f}; INR {ymin:.2f} to {ymax:.2f}. Dashed gross, solid modeled net.")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{label}" viewBox="0 0 {width} {height}">'
            f'<path d="M52 {y(0):.2f} H{width-20}" stroke="currentColor" opacity=".7"/>{line}'
            f'<polyline points="{path(1)}" stroke="currentColor" stroke-dasharray="5 4" fill="none" stroke-width="2"/>'
            f'<polyline points="{path(2)}" stroke="currentColor" fill="none" stroke-width="3"/>'
            f'<text x="52" y="{height-14}" fill="currentColor" font-size="11">{xmin:.2f}</text>'
            f'<text x="{width-20}" text-anchor="end" y="{height-14}" fill="currentColor" font-size="11">{xmax:.2f}</text>'
            '</svg>')
