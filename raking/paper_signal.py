"""Typed read-only paper-signal projection for staging; not a live trading engine.

Existing records are evidence, not proof of fills, execution or strategy identity.
No broker clients, store writes, strategy evaluations or alert paths are used.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from math import isfinite
from typing import Any, Literal, Mapping
from zoneinfo import ZoneInfo
import re

from .costs import opt_charges

InstrumentKind = Literal["option", "equity_swing"]
PaperSide = Literal["CE", "PE", "LONG"]
ConditionStatus = Literal["met", "failed", "unknown"]
IST = ZoneInfo("Asia/Kolkata")
# Match the existing strict snapshot text boundary; never serialize raw source records.
_PROHIBITED = re.compile(
    r"(?i)(api[_ -]?key|access[_ -]?token|refresh[_ -]?token|password|secret|chat[_ -]?id|@|bearer\s)"
)
# Raw network identifiers and token-like text are not intended to be public.
_LONG_TOKEN = re.compile(r"[A-Za-z0-9_-]{48,}")


class SignalProjectionError(ValueError):
    """A source record cannot be safely represented as public paper data."""


@dataclass(frozen=True)
class ConditionEvidence:
    """A recorded binary check; no inferred status from narrative or grades."""

    name: str
    status: ConditionStatus
    source: str


@dataclass(frozen=True)
class PaperSignal:
    """Immutable, validated record projection; null is missing and never zero."""

    id: str
    instrument_kind: InstrumentKind
    symbol: str
    side: PaperSide
    group: str | None
    strategy_id: str | None
    strategy_name: str | None
    setup: str | None
    rules_version: str | None
    timestamp: str
    timestamp_precision: Literal["minute", "date"]
    entry: float | None
    stop: float | None
    targets: tuple[float, ...]
    price_basis: str
    option_entry: float | None
    option_stop: float | None
    option_targets: tuple[float, ...]
    option_exit: float | None
    option_contract: str | None
    option_expiry: str | None
    option_strike: float | None
    lot_size: int | None
    quantity: int | None
    score: float | None
    grade: str | None
    reasons: tuple[str, ...]
    supporting_notes: tuple[str, ...]
    adverse_notes: tuple[str, ...]
    conditions: tuple[ConditionEvidence, ...]
    condition_evidence_available: bool
    recorded_status: str | None
    blocked: bool | None
    block_reason: str | None
    recorded_result: str | None
    cost_estimate: float | None
    cost_basis: str | None
    cost_unavailable_reason: str | None
    rsi2: float | None

    def public_payload(self) -> dict[str, Any]:
        """Emit only explicitly approved fields, using JSON-native primitives."""
        return {
            "id": self.id, "instrument_kind": self.instrument_kind, "symbol": self.symbol,
            "side": self.side, "group": self.group, "strategy_id": self.strategy_id,
            "strategy_name": self.strategy_name, "setup": self.setup, "rules_version": self.rules_version,
            "timestamp": self.timestamp, "timestamp_precision": self.timestamp_precision,
            "entry": self.entry, "stop": self.stop, "targets": list(self.targets),
            "price_basis": self.price_basis, "option_entry": self.option_entry,
            "option_stop": self.option_stop, "option_targets": list(self.option_targets),
            "option_exit": self.option_exit, "option_contract": self.option_contract,
            "option_expiry": self.option_expiry, "option_strike": self.option_strike,
            "lot_size": self.lot_size, "quantity": self.quantity,
            "score": self.score, "grade": self.grade, "reasons": list(self.reasons),
            "supporting_notes": list(self.supporting_notes), "adverse_notes": list(self.adverse_notes),
            "conditions": [
                {"name": condition.name, "status": condition.status, "source": condition.source}
                for condition in self.conditions
            ],
            "condition_evidence_available": self.condition_evidence_available,
            "recorded_status": self.recorded_status,
            "blocked": self.blocked, "block_reason": self.block_reason,
            "recorded_result": self.recorded_result, "cost_estimate": self.cost_estimate,
            "cost_basis": self.cost_basis, "cost_unavailable_reason": self.cost_unavailable_reason,
            "rsi2": self.rsi2,
        }


# A fixed field set allows a later snapshot contract to assert its exact public shape.
PUBLIC_PAPER_SIGNAL_FIELDS = frozenset({
    "id", "instrument_kind", "symbol", "side", "group", "strategy_id", "strategy_name", "setup",
    "rules_version", "timestamp", "timestamp_precision", "entry", "stop", "targets", "price_basis",
    "option_entry", "option_stop", "option_targets", "option_exit", "option_contract",
    "option_expiry", "option_strike", "lot_size", "quantity",
    "score", "grade", "reasons", "supporting_notes", "adverse_notes", "conditions",
    "condition_evidence_available", "recorded_status", "blocked",
    "block_reason", "recorded_result", "cost_estimate", "cost_basis", "cost_unavailable_reason", "rsi2",
})


def _text(value: object, name: str, limit: int = 240) -> str | None:
    if value is None:
        return None
    if (
        not isinstance(value, str) or not value or len(value) > limit
        or not value.isprintable() or _PROHIBITED.search(value) or _LONG_TOKEN.search(value)
    ):
        raise SignalProjectionError(f"invalid or non-public {name}")
    return value


def _symbol(value: object, name: str) -> str:
    symbol = _required_text(value, name, 32)
    compact = re.sub(r"[\s_/-]", "", symbol.upper())
    if compact.startswith(("BTC", "BITCOIN", "CRUDEOIL")) or compact == "CRUDE":
        raise SignalProjectionError("excluded instrument")
    return symbol


def _required_text(value: object, name: str, limit: int = 128) -> str:
    result = _text(value, name, limit)
    if result is None:
        raise SignalProjectionError(f"missing {name}")
    return result


def _num(value: object, name: str, *, minimum: float = 0, maximum: float | None = None) -> float | None:
    if value is None:
        return None
    if not isinstance(value, (float, int)) or type(value) not in (float, int):
        raise SignalProjectionError(f"invalid numeric {name}")
    try:
        number = float(value)
    except (ValueError, OverflowError) as exc:
        raise SignalProjectionError(f"invalid numeric {name}") from exc
    if not isfinite(number) or number < minimum or (maximum is not None and number > maximum):
        raise SignalProjectionError(f"out-of-range {name}")
    return number


def _qty(value: object, name: str) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value <= 0:
        raise SignalProjectionError(f"invalid {name}")
    return value


def _date(value: object, name: str) -> date:
    try:
        raw = _required_text(value, name, 10)
        parsed = date.fromisoformat(raw)
        if parsed.isoformat() != raw:
            raise ValueError
        return parsed
    except ValueError as exc:
        raise SignalProjectionError(f"invalid {name}") from exc


def _texts(value: object, name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or len(value) > 64:
        raise SignalProjectionError(f"invalid {name}")
    return tuple(_required_text(item, name, 240) for item in value)


def _conditions(record: Mapping[str, Any]) -> tuple[ConditionEvidence, ...]:
    # Accept only a recorded, signal-specific mapping. Never borrow live_state
    # checks from a different candle. Reasons and score-notes are not booleans.
    value = record.get("conditions")
    alias = record.get("checks")
    if value is None:
        value, source = alias, "checks"
    else:
        source = "conditions"
        if alias is not None and alias != value:
            raise SignalProjectionError("conflicting condition evidence")
    if value is None:
        return ()
    if not isinstance(value, Mapping) or len(value) > 64:
        raise SignalProjectionError("invalid condition evidence")
    result = []
    for key, status in value.items():
        name = _required_text(key, "condition name", 128)
        if status is not None and type(status) is not bool:
            raise SignalProjectionError("condition status must be boolean or null")
        label: ConditionStatus = "met" if status is True else "failed" if status is False else "unknown"
        result.append(ConditionEvidence(name, label, source))
    return tuple(sorted(result, key=lambda item: item.name))


def _notes(record: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    raw = record.get("score_notes")
    if raw is None:
        return (), ()
    if not isinstance(raw, Mapping):
        raise SignalProjectionError("invalid score notes")
    return _texts(raw.get("plus"), "supporting note"), _texts(raw.get("minus"), "adverse note")


def _target(value: object, name: str) -> tuple[float, ...]:
    number = _num(value, name)
    return () if number is None else (number,)


def _signal_timestamp(record: Mapping[str, Any], day: date) -> tuple[str, Literal["minute", "date"]]:
    raw = record.get("signal_time")
    if raw is None:
        return day.isoformat(), "date"
    try:
        text = _required_text(raw, "signal time", 5)
        if not re.fullmatch(r"\d{2}:\d{2}", text):
            raise ValueError
        stamp = datetime.combine(day, time.fromisoformat(text), tzinfo=IST)
        return stamp.isoformat(timespec="minutes"), "minute"
    except ValueError as exc:
        raise SignalProjectionError("invalid signal time") from exc


def _cost(
    record: Mapping[str, Any], day: date, symbol: str, entry: float | None,
    exit_: float | None, lot: int | None, result: str | None,
) -> tuple[float | None, str | None, str | None]:
    if result not in {"TP", "SL", "TIME"}:
        return None, None, "no_closed_option_record"
    if entry is None or entry <= 0 or exit_ is None or lot is None:
        return None, None, "missing_recorded_premium_or_lot"
    # Legacy exit time alone is insufficient evidence of the calendar date.
    # The rates helper models a single date; cross-date charges are not claimed.
    raw = record.get("exit_date")
    if raw is None:
        return None, None, "missing_recorded_exit_date"
    exit_date = _date(raw, "exit date")
    if exit_date != day:
        return None, None, "cross_date_cost_model_unavailable"
    try:
        estimate = opt_charges(entry, exit_, lot, day, symbol=symbol)
    except (ValueError, OverflowError):
        return None, None, "applicable_cost_schedule_unavailable"
    if not isfinite(estimate):
        return None, None, "applicable_cost_schedule_unavailable"
    return estimate, "recorded_same_day_premiums_lot_and_date_costs_default_brokerage", None


def option_signal(record: Mapping[str, Any], *, key: str | None = None) -> PaperSignal:
    """Project one existing option-buy record without inventing execution evidence."""
    identifier = _required_text(record.get("id"), "id")
    if key is not None and identifier != key:
        raise SignalProjectionError("signal identity does not match mapping key")
    symbol = _symbol(record.get("symbol") or record.get("index"), "symbol")
    side = record.get("side")
    if side not in ("CE", "PE"):
        raise SignalProjectionError("option record must be CE or PE buy")
    if record.get("action") not in (None, "BUY") or record.get("order_side") not in (None, "BUY"):
        raise SignalProjectionError("option record must be a buy")
    day = _date(record.get("day"), "signal date")
    stamp, precision = _signal_timestamp(record, day)
    premium = _num(record.get("opt_entry"), "option entry")
    exit_ = _num(record.get("opt_exit"), "option exit")
    lot = _qty(record.get("lot_size"), "lot size")
    result = _text(record.get("result"), "result", 16)
    cost, basis, cost_gap = _cost(record, day, symbol, premium, exit_, lot, result)
    blocked = record.get("blocked")
    if blocked is not None and type(blocked) is not bool:
        raise SignalProjectionError("invalid recorded blocked status")
    plus, minus = _notes(record)
    return PaperSignal(
        id=identifier, instrument_kind="option", symbol=symbol, side=side,
        group=_text(record.get("group"), "group", 24),
        strategy_id=_text(record.get("strategy_id"), "strategy id", 64),
        strategy_name=_text(record.get("strategy"), "strategy name", 64),
        setup=_text(record.get("setup"), "setup", 64),
        rules_version=_text(record.get("rules_version"), "rules version", 64),
        timestamp=stamp, timestamp_precision=precision,
        entry=_num(record.get("entry"), "entry"), stop=_num(record.get("sl"), "stop"),
        targets=_target(record.get("tp"), "target"), price_basis="recorded_underlying_futures_levels",
        option_entry=premium, option_stop=_num(record.get("opt_sl"), "option stop"),
        option_targets=_target(record.get("opt_tp"), "option target"), option_exit=exit_,
        option_contract=_text(record.get("option"), "option contract", 80),
        option_expiry=_date(record["expiry"], "option expiry").isoformat() if record.get("expiry") is not None else None,
        option_strike=_num(record.get("strike"), "option strike"),
        lot_size=lot, quantity=None, score=_num(record.get("score"), "score", maximum=100),
        grade=_text(record.get("grade"), "grade", 8),
        reasons=_texts(record.get("reasons"), "reason"),
        supporting_notes=plus, adverse_notes=minus, conditions=_conditions(record),
        condition_evidence_available=record.get("conditions") is not None or record.get("checks") is not None,
        recorded_status="open" if result == "OPEN" else "closed" if result in {"TP", "SL", "TIME"} else None,
        blocked=blocked, block_reason=_text(record.get("block_reason"), "block reason"),
        recorded_result=result, cost_estimate=cost, cost_basis=basis,
        cost_unavailable_reason=cost_gap, rsi2=None,
    )


def swing_signal(record: Mapping[str, Any], *, status: str) -> PaperSignal:
    """Project a distinct equity-swing long candidate/record from its source date."""
    if status not in ("pending", "open", "closed"):
        raise SignalProjectionError("invalid swing cohort")
    if record.get("side") not in (None, "LONG") or record.get("action") not in (None, "BUY"):
        raise SignalProjectionError("swing record must be long-only")
    symbol = _symbol(record.get("sym"), "swing symbol")
    day = _date(record.get("signal"), "swing signal date")
    identifier = f"{day.isoformat()}|{symbol}"
    explicit = record.get("id")
    if explicit is not None and explicit != identifier:
        raise SignalProjectionError("swing identity does not match source date and symbol")
    entry = record.get("entry")
    price_basis = "recorded_equity_entry"
    if entry is None:
        entry, price_basis = record.get("limit"), "recorded_equity_limit"
    plus, minus = _notes(record)
    return PaperSignal(
        id=identifier, instrument_kind="equity_swing", symbol=symbol, side="LONG", group="SWING",
        strategy_id=_text(record.get("strategy_id"), "strategy id", 64),
        strategy_name=_text(record.get("strategy"), "strategy name", 64),
        setup=_text(record.get("setup"), "setup", 64),
        rules_version=_text(record.get("rules_version"), "rules version", 64),
        timestamp=day.isoformat(), timestamp_precision="date", entry=_num(entry, "swing entry"),
        stop=_num(record.get("sl"), "swing stop"), targets=_target(record.get("tp"), "swing target"),
        price_basis=price_basis, option_entry=None, option_stop=None, option_targets=(), option_exit=None,
        option_contract=None, option_expiry=None, option_strike=None,
        lot_size=None, quantity=_qty(record.get("qty"), "share quantity"),
        score=_num(record.get("score"), "score", maximum=100), grade=_text(record.get("grade"), "grade", 8),
        reasons=_texts(record.get("reasons"), "reason"), supporting_notes=plus, adverse_notes=minus,
        conditions=_conditions(record),
        condition_evidence_available=record.get("conditions") is not None or record.get("checks") is not None,
        recorded_status=status, blocked=None, block_reason=None,
        recorded_result=_text(record.get("why"), "swing result", 120),
        cost_estimate=None, cost_basis=None, cost_unavailable_reason="equity_cost_model_unavailable",
        rsi2=_num(record.get("rsi2"), "RSI2", maximum=100),
    )


def project_paper_signals(
    options: Mapping[str, Mapping[str, Any]], swing: Mapping[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Project source records in deterministic order; fail closed on invalid input."""
    result = {}
    for key, record in options.items():
        if not isinstance(record, Mapping):
            raise SignalProjectionError("option record must be an object")
        signal = option_signal(record, key=key)
        result[signal.id] = signal.public_payload()
    if swing is not None:
        for cohort in ("pending", "open", "closed"):
            rows = swing.get(cohort)
            if not isinstance(rows, list):
                raise SignalProjectionError("swing cohort must be a list")
            for record in rows:
                if not isinstance(record, Mapping):
                    raise SignalProjectionError("swing record must be an object")
                signal = swing_signal(record, status=cohort)
                if signal.id in result:
                    raise SignalProjectionError("duplicate paper signal identity")
                result[signal.id] = signal.public_payload()
    return dict(sorted(result.items()))
