"""Dated market-contract validation for live and research data."""
from __future__ import annotations

from datetime import date
import re


class ContractDataError(RuntimeError):
    """A required exchange contract field is missing or ambiguous."""


def contract_lot_size(index: str, trade_day: date, future_record: dict | None) -> int:
    """Return a positive lot size from the dated future contract record."""
    if not isinstance(future_record, dict):
        raise ContractDataError(f"{index} has no future contract record for {trade_day:%Y-%m-%d}")
    raw = future_record.get("lot_size")
    if isinstance(raw, bool) or isinstance(raw, float) or raw is None:
        raise ContractDataError(
            f"{index} has no valid lot_size in the future contract record for {trade_day:%Y-%m-%d}"
        )
    if isinstance(raw, int):
        lot = raw
    elif isinstance(raw, str) and re.fullmatch(r"[0-9]+", raw.strip()):
        lot = int(raw.strip())
    else:
        raise ContractDataError(
            f"{index} has no valid lot_size in the future contract record for {trade_day:%Y-%m-%d}"
        )
    if lot <= 0:
        raise ContractDataError(
            f"{index} has invalid lot_size={lot} in the future contract record for {trade_day:%Y-%m-%d}"
        )
    instrument = future_record.get("instrument_key") or future_record.get("trading_symbol")
    if not instrument:
        raise ContractDataError(
            f"{index} future contract has no instrument identity for {trade_day:%Y-%m-%d}"
        )
    return lot


def validated_option_expiry(
    index: str,
    trade_day: date,
    expiries: list[date],
    selected: date | None,
) -> date | None:
    """Verify that a selected expiry came from this index's contract list."""
    if selected is None:
        if expiries:
            raise ContractDataError(
                f"{index} has contract expiries but no usable expiry for {trade_day:%Y-%m-%d}"
            )
        return None
    if selected not in expiries:
        raise ContractDataError(
            f"{index} selected expiry {selected:%Y-%m-%d} not present in its contract list "
            f"for {trade_day:%Y-%m-%d}"
        )
    return selected


def option_contract_lot_size(
    index: str,
    trade_day: date,
    expiry: date,
    option_record: dict | None,
) -> int:
    """Validate and return lot size from the actual dated option contract."""
    if not isinstance(option_record, dict):
        raise ContractDataError(
            f"{index} has no option contract record for expiry {expiry:%Y-%m-%d}"
        )
    instrument = option_record.get("instrument_key") or option_record.get("trading_symbol")
    if not instrument:
        raise ContractDataError(
            f"{index} option contract on {trade_day:%Y-%m-%d} has no instrument identity"
        )
    raw_expiry = option_record.get("expiry_date") or option_record.get("expiry")
    if isinstance(raw_expiry, date):
        contract_expiry = raw_expiry
    elif isinstance(raw_expiry, str):
        contract_expiry = date.fromisoformat(raw_expiry[:10])
    else:
        raise ContractDataError(
            f"{index} option contract {instrument} has no valid expiry"
        )
    if contract_expiry != expiry:
        raise ContractDataError(
            f"{index} option contract {instrument} expiry {contract_expiry:%Y-%m-%d} "
            f"does not match selected expiry {expiry:%Y-%m-%d}"
        )
    raw = option_record.get("lot_size")
    if isinstance(raw, bool) or isinstance(raw, float) or raw is None:
        raise ContractDataError(
            f"{index} option contract {instrument} has no valid lot_size"
        )
    if isinstance(raw, int):
        lot = raw
    elif isinstance(raw, str) and re.fullmatch(r"[0-9]+", raw.strip()):
        lot = int(raw.strip())
    else:
        raise ContractDataError(
            f"{index} option contract {instrument} has no valid lot_size"
        )
    if lot <= 0:
        raise ContractDataError(
            f"{index} option contract {instrument} has invalid lot_size={lot}"
        )
    return lot


def crosscheck_lot_history(
    index: str,
    expiry: date,
    live_lot: int,
    history_lot_size: int | None | object = ...,
) -> int:
    """Cross-check the live lot against the expiry-based WP1 history source."""
    if history_lot_size is ...:
        try:
            from .costs import lot_size
            expected = lot_size(index.upper(), expiry)
        except ModuleNotFoundError as exc:
            raise ContractDataError(
                f"{index} lot history source WP1 is unavailable for expiry "
                f"{expiry:%Y-%m-%d}"
            ) from exc
    else:
        expected = history_lot_size
    if expected is None:
        raise ContractDataError(
            f"{index} lot history has no dated record for expiry "
            f"{expiry:%Y-%m-%d}"
        )
    if live_lot != expected:
        raise ContractDataError(
            f"{index} live/option lot {live_lot} does not match dated history "
            f"lot {expected} for expiry {expiry:%Y-%m-%d}"
        )
    return live_lot
