"""Pure, paper-only what-if sizing; full-premium-defined risk, no persistence."""
from __future__ import annotations

from datetime import date
from math import floor, isfinite
from typing import Any

from .costs import opt_charges


def _positive(value: float, name: str, *, zero: bool = False) -> float:
    if type(value) not in (int, float):
        raise ValueError(f"invalid {name}")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError(f"invalid {name}") from exc
    if not isfinite(result) or result < 0 or (result == 0 and not zero):
        raise ValueError(f"invalid {name}")
    return result


def fee_coefficients(trade_date: date, *, symbol: str, brokerage_round_trip: float = 80.) -> dict[str, float]:
    """Return verified affine fee model: fixed + buy_rate*paid*qty + sell_rate*received*qty."""
    if type(trade_date) is not date or not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("invalid cost date or symbol")
    brokerage = _positive(brokerage_round_trip, "brokerage", zero=True)
    fixed = opt_charges(0, 0, 1, trade_date, brokerage, symbol)
    # Derive linear coefficients from the sole date-aware charge implementation.
    # A larger unit reference minimizes floating-point cancellation of the fixed fee.
    reference = 100000.
    buy = (opt_charges(reference, 0, 1, trade_date, brokerage, symbol) - fixed)/reference
    sell = (opt_charges(0, reference, 1, trade_date, brokerage, symbol) - fixed)/reference
    if not all(isfinite(v) and v >= 0 for v in (fixed, buy, sell)) or sell >= 1:
        raise ValueError("invalid fee model")
    return {"fixed": fixed, "buy_rate": buy, "sell_rate": sell}


def calculate_sizing(capital: float, risk_pct: float, premium: float, lot_size: int, trade_date: date, *,
                     symbol: str, brokerage_round_trip: float = 80., slippage_pct: float = .5) -> dict[str, Any]:
    """Return floor-sized whole option lots under both premium and full-loss budgets.

    One hypothetical grouped entry/exit order; zero exit uses the same conservative
    round-trip model, not actual expiry exercise charges. Risk_pct and slippage_pct
    are percentages (1 = 1%). No stop-based leverage; sizing is informational only.
    """
    cap = _positive(capital, "capital", zero=True)
    risk = _positive(risk_pct, "risk percent", zero=True)
    px = _positive(premium, "premium")
    slip = _positive(slippage_pct, "slippage percent", zero=True)
    if risk > 100 or slip >= 100 or type(lot_size) is not int or lot_size < 1:
        raise ValueError("invalid risk, slippage or lot size")
    rates = fee_coefficients(trade_date, symbol=symbol, brokerage_round_trip=brokerage_round_trip)
    paid = px*(1+slip/100)
    received_flat = px*(1-slip/100)
    risk_budget = cap*(risk/100)
    budget = min(cap, risk_budget)
    fixed = rates["fixed"]
    loss_per_lot = paid*lot_size*(1+rates["buy_rate"])
    if not isfinite(loss_per_lot) or loss_per_lot <= 0 or budget/loss_per_lot > 2**53-1:
        raise ValueError("sizing exceeds safe numeric range")
    count = max(0, floor((budget-fixed)/loss_per_lot)) if budget >= fixed else 0
    def loss(n: int) -> float:
        qty = n*lot_size
        return (paid*qty + opt_charges(paid, 0, qty, trade_date, brokerage_round_trip, symbol)) if n else 0.
    # Verify the floor against actual fee helper; do not admit a lot over budget due to rounding.
    if count and loss(count) > budget:
        count -= 1
    if loss(count+1) <= budget:
        count += 1
    qty = count*lot_size
    if qty > 2**53-1:
        raise ValueError("quantity exceeds safe numeric range")
    premium_paid = paid*qty
    max_loss = loss(count)
    cost_drag = 0.
    fees_at_unchanged = 0.
    break_even = None
    if qty:
        fees_at_unchanged = opt_charges(paid, received_flat, qty, trade_date, brokerage_round_trip, symbol)
        cost_drag = (paid-received_flat)*qty + fees_at_unchanged
        break_even = max_loss/(qty*(1-slip/100)*(1-rates["sell_rate"]))
    if not all(isfinite(v) for v in (premium_paid, max_loss, cost_drag, fees_at_unchanged)) or (break_even is not None and not isfinite(break_even)):
        raise ValueError("sizing exceeds safe numeric range")
    return {"lots_allowed":count,"quantity":qty,"capital_budget":cap,"risk_budget":risk_budget,
            "premium_paid":premium_paid,"max_loss":max_loss,"cost_drag":cost_drag,
            "fees_at_unchanged_premium":fees_at_unchanged,
            "break_even_premium":break_even,"break_even_premium_move":break_even-px if break_even is not None else None,
            "policy_option_lots":1,"policy_swing_quantity":10,
            "basis":"What-if only; full premium plus adverse entry slippage and conservative modeled closing fees at zero. Cost drag assumes unchanged quoted premium. No real orders."}


def build_sizing_context(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Return only validated recorded option contract inputs and public model coefficients.

    No user capital, risk preference, current market premium, live quote or order state.
    Fee dates are the signal day; all values remain historical paper observations.
    """
    from .staging_snapshot import validate_staging_snapshot
    validate_staging_snapshot(snapshot)
    contracts: list[dict[str, Any]] = []
    for key, signal in snapshot["signals"].items():
        if signal["instrument_kind"] != "option":
            continue
        premium, lot = signal["option_entry"], signal["lot_size"]
        if premium is None or premium <= 0 or lot is None:
            continue
        day = date.fromisoformat(signal["timestamp"][:10])
        try:
            rates = fee_coefficients(day, symbol=signal["symbol"])
        except (ValueError, TypeError, OverflowError):
            continue
        contracts.append({"id":key,"symbol":signal["symbol"],"side":signal["side"],
                          "contract":signal["option_contract"],"expiry":signal["option_expiry"],
                          "recorded_at":signal["timestamp"],"trade_date":day.isoformat(),
                          "premium":premium,"lot_size":lot,"fees":rates})
    return {"contracts":contracts,"policy_option_lots":1,"policy_swing_quantity":10,
            "brokerage_round_trip":80.,"slippage_pct":.5,
            "basis":"Historical recorded paper option premium and quantity; fee schedule on recorded signal day; not a live quote or recommendation."}
