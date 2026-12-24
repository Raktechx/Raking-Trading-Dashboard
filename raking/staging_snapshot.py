"""Versioned public staging snapshot; separate from the legacy live contract.

All input is explicit, local and read-only. This module has no network, scan,
alert, live-store, order or legacy-publisher hooks. No implied source freshness.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Mapping, NoReturn

from .costs import lot_size, opt_charges
from .operations_health import validate_operations
from .index_check_evidence import project_index_checks, validate_index_checks
from .paper_signal import PUBLIC_PAPER_SIGNAL_FIELDS, project_paper_signals
from .paper_ledger import PUBLIC_PAPER_LEDGER_FIELDS, build_paper_ledger, reconcile_totals

SCHEMA_VERSION = 3
CONTRACT_VERSION = "staging-paper-3.0"
STALE_AFTER_MINUTES = 15
GROUPS = ("INDEX", "STOCK", "SWING", "UNKNOWN")
COHORTS = ("unblocked-recorded", "blocked-counterfactual", "unknown")
FEED_NAMES = ("NIFTY", "BANKNIFTY", "SENSEX", "STOCKS", "SWING")
COMPONENT_NAMES = ("scan", "swing", "snapshot")
FEED_STATES = {"ok", "stale", "error", "unavailable", "market_closed"}
COMPONENT_STATES = {"ok", "error", "skipped", "unavailable"}
TOP_FIELDS = {
    "schema_version", "contract_version", "generated_at", "source_observed_at",
    "source_id", "source_time_basis", "source_freshness_at_build", "health", "signals", "ledger",
    "counts", "reconciliation", "content_sha256", "operations", "index_checks",
}
LEDGER_FIELDS = PUBLIC_PAPER_LEDGER_FIELDS
_PROHIBITED = re.compile(
    r"(?i)(api[_ -]?key|access[_ -]?token|refresh[_ -]?token|password|secret|chat[_ -]?id|@|bearer\s)"
)
_LONG_TOKEN = re.compile(r"[A-Za-z0-9_-]{48,}")
_HASH = re.compile(r"[0-9a-f]{64}")


class StagingSnapshotError(ValueError):
    """A staging snapshot/source failed the public contract or integrity checks."""


def _fail(field: str) -> NoReturn:
    raise StagingSnapshotError(f"invalid staging {field}")


def _object(value: object, fields: set | frozenset, name: str) -> dict:
    if not isinstance(value, dict) or set(value) != fields:
        _fail(name)
    return value  # type: ignore[return-value]


def _text(value: object, name: str, *, optional: bool = False, limit: int = 240) -> str | None:
    if optional and value is None:
        return None
    if (
        not isinstance(value, str) or not value or len(value) > limit or not value.isprintable()
        or _PROHIBITED.search(value) or _LONG_TOKEN.search(value)
    ):
        _fail(name)
    return value  # type: ignore[return-value]


def _known(value: object, choices: tuple | set, name: str, *, nullable: bool = False) -> None:
    if nullable and value is None:
        return
    if not isinstance(value, str) or value not in choices:
        _fail(name)


def _number(value: object, name: str, *, minimum: float | None = None, maximum: float | None = None) -> None:
    if value is None:
        return
    if type(value) not in (int, float):
        _fail(name)
    try:
        n = float(value)  # type: ignore[arg-type]
    except (ValueError, OverflowError):
        _fail(name)
    if not math.isfinite(n) or (minimum is not None and n < minimum) or (maximum is not None and n > maximum):
        _fail(name)


def _int(value: object, name: str, *, optional: bool = False, minimum: int = 0) -> None:
    if optional and value is None:
        return
    if type(value) is not int or value < minimum:
        _fail(name)


def _bool(value: object, name: str, *, optional: bool = False) -> None:
    if optional and value is None:
        return
    if type(value) is not bool:
        _fail(name)


def _stamp(value: object, name: str, *, optional: bool = False) -> str | None:
    if optional and value is None:
        return None
    try:
        if isinstance(value, datetime):
            d = value
        elif isinstance(value, str) and len(value) <= 40:
            d = datetime.fromisoformat(value.replace("Z", "+00:00"))
        else:
            raise ValueError
        if d.tzinfo is None or d.utcoffset() is None:
            raise ValueError
        return d.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError) as exc:
        raise StagingSnapshotError(f"invalid staging {name}") from exc


def _canonical_timestamp(value: object, name: str, *, optional: bool = False) -> None:
    normalized = _stamp(value, name, optional=optional)
    if normalized != value:
        _fail(name)


def _when(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _date_only(value: object, name: str, *, optional: bool = False) -> None:
    if optional and value is None:
        return
    if not isinstance(value, str):
        _fail(name)
    try:
        if datetime.strptime(value, "%Y-%m-%d").date().isoformat() != value:
            _fail(name)
    except ValueError as exc:
        raise StagingSnapshotError(f"invalid staging {name}") from exc


def _hhmm(value: object, name: str) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not re.fullmatch(r"\d{2}:\d{2}", value):
        _fail(name)
    try:
        datetime.strptime(value, "%H:%M")
    except ValueError as exc:
        raise StagingSnapshotError(f"invalid staging {name}") from exc


def canonical_staging_json(value: object) -> str:
    """Deterministic JSON; non-finite values and unsupported objects are errors."""
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (ValueError, TypeError, OverflowError) as exc:
        raise StagingSnapshotError("invalid staging JSON") from exc


def _digest(value: object) -> str:
    return hashlib.sha256(canonical_staging_json(value).encode("utf-8")).hexdigest()


def _public_health(raw: Mapping[str, Any] | None, *, generated_at: str) -> dict[str, Any]:
    """Allowlist fixed health sources/components, timestamps and scalar labels only."""
    if raw is None:
        return {
            "reported_at": None, "last_scan_at": None, "market_closed": None,
            "components": {key: "unavailable" for key in COMPONENT_NAMES},
            "sources": {key: {"status": "unavailable", "last_recorded_check": None,
                             "last_good_check": None, "stale_fallback": False} for key in FEED_NAMES},
        }
    if not isinstance(raw, Mapping):
        _fail("health source")
    sources, components = raw.get("sources"), raw.get("components")
    if not isinstance(sources, Mapping) or not isinstance(components, Mapping):
        _fail("health source")
    out: dict[str, Any] = {
        "reported_at": _stamp(raw.get("cycle_finished_at"), "health time", optional=True),
        "last_scan_at": _stamp(raw.get("last_scan_at"), "last scan", optional=True),
        "market_closed": raw.get("market_closed"),
        "components": {key: components.get(key, "unavailable") for key in COMPONENT_NAMES},
        "sources": {},
    }
    for name in FEED_NAMES:
        item = sources.get(name, {})
        if not isinstance(item, Mapping):
            _fail("health source")
        out["sources"][name] = {
            "status": item.get("status", "unavailable"),
            "last_recorded_check": _stamp(item.get("last_recorded_check"), "feed time", optional=True),
            "last_good_check": _stamp(item.get("last_good_check"), "last good feed time", optional=True),
            "stale_fallback": item.get("stale_fallback", False),
        }
    _validate_health(out, generated_at)
    return out


def _validate_health(health: object, generated_at: str) -> None:
    data = _object(health, {"reported_at", "last_scan_at", "market_closed", "components", "sources"}, "health")
    checked = _when(generated_at)

    def stamp_not_future(value: object) -> None:
        _canonical_timestamp(value, "health time", optional=True)
        if isinstance(value, str) and _when(value) > checked:
            _fail("future health timestamp")

    stamp_not_future(data["reported_at"])
    stamp_not_future(data["last_scan_at"])
    _bool(data["market_closed"], "market_closed", optional=True)
    components = _object(data["components"], set(COMPONENT_NAMES), "health components")
    for status in components.values():
        _known(status, COMPONENT_STATES, "component status")
    feeds = _object(data["sources"], set(FEED_NAMES), "health sources")
    for value in feeds.values():
        row = _object(value, {"status", "last_recorded_check", "last_good_check", "stale_fallback"}, "feed record")
        _known(row["status"], FEED_STATES, "feed state")
        stamp_not_future(row["last_recorded_check"])
        stamp_not_future(row["last_good_check"])
        _bool(row["stale_fallback"], "feed stale flag")


def _validate_signal(row: object, key: str) -> None:
    data = _object(row, PUBLIC_PAPER_SIGNAL_FIELDS, "signal fields")
    if data["id"] != key:
        _fail("signal mapping identity")
    for name in ("id", "symbol"):
        _text(data[name], name)
    _known(data["instrument_kind"], ("option", "equity_swing"), "instrument kind")
    _known(data["side"], ("CE", "PE") if data["instrument_kind"] == "option" else ("LONG",), "side")
    for name in ("group", "strategy_id", "strategy_name", "setup", "rules_version", "grade", "recorded_result", "block_reason", "option_contract"):
        _text(data[name], name, optional=True)
    for name in ("entry", "stop", "option_entry", "option_stop", "option_exit", "option_strike", "cost_estimate"):
        _number(data[name], name, minimum=0)
    _date_only(data["option_expiry"], "option expiry", optional=True)
    for name in ("score", "rsi2"):
        _number(data[name], name, minimum=0, maximum=100)
    for name in ("targets", "option_targets"):
        if not isinstance(data[name], list) or len(data[name]) > 64:
            _fail(name)
        for item in data[name]:
            if item is None:
                _fail(name)
            _number(item, name, minimum=0)
    for name in ("lot_size", "quantity"):
        _int(data[name], name, optional=True, minimum=1)
    for name in ("reasons", "supporting_notes", "adverse_notes"):
        if not isinstance(data[name], list) or len(data[name]) > 64:
            _fail(name)
        for item in data[name]:
            _text(item, name)
    _bool(data["blocked"], "blocked", optional=True)
    _bool(data["condition_evidence_available"], "condition evidence")
    _known(data["recorded_status"], ("pending", "open", "closed"), "recorded status", nullable=True)
    _known(data["price_basis"], ("recorded_underlying_futures_levels", "recorded_equity_entry", "recorded_equity_limit"), "price basis")
    _known(data["timestamp_precision"], ("date", "minute"), "timestamp precision")
    if data["timestamp_precision"] == "date":
        _date_only(data["timestamp"], "signal date")
    else:
        # C1 emits canonical IST minute precision (not build UTC).
        if not isinstance(data["timestamp"], str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}\+05:30", data["timestamp"]):
            _fail("signal timestamp")
        _stamp(data["timestamp"], "signal timestamp")
    _known(data["cost_basis"], ("recorded_same_day_premiums_lot_and_date_costs_default_brokerage",),
           "cost basis", nullable=True)
    _known(data["cost_unavailable_reason"], (
        "no_closed_option_record", "missing_recorded_premium_or_lot", "missing_recorded_exit_date",
        "cross_date_cost_model_unavailable", "applicable_cost_schedule_unavailable",
        "equity_cost_model_unavailable",
    ), "cost unavailable reason", nullable=True)
    if (data["cost_estimate"] is None) != (data["cost_basis"] is None):
        _fail("signal cost basis")
    if (data["cost_estimate"] is None) != (data["cost_unavailable_reason"] is not None):
        _fail("signal cost availability")
    if data["instrument_kind"] == "equity_swing" and (
        data["lot_size"] is not None or data["cost_estimate"] is not None
        or any(data[name] is not None for name in ("option_entry", "option_stop", "option_exit", "option_contract", "option_expiry", "option_strike"))
        or data["option_targets"]
    ):
        _fail("equity option fields")
    if data["instrument_kind"] == "option" and data["quantity"] is not None:
        _fail("option share quantity")
    conditions = data["conditions"]
    if not isinstance(conditions, list) or len(conditions) > 64 or (conditions and not data["condition_evidence_available"]):
        _fail("conditions")
    names = []
    for item in conditions:
        evidence = _object(item, {"name", "status", "source"}, "condition")
        condition_name = _text(evidence["name"], "condition name", limit=128)
        assert condition_name is not None
        names.append(condition_name)
        _known(evidence["status"], ("met", "failed", "unknown"), "condition status")
        _known(evidence["source"], ("conditions", "checks"), "condition source")
    if names != sorted(set(names)):
        _fail("condition names")


def _validate_ledger(row: object, key: str, signal: dict) -> None:
    item = _object(row, LEDGER_FIELDS, "ledger fields")
    if item["id"] != key or item["symbol"] != signal["symbol"] or item["side"] != signal["side"]:
        _fail("ledger identity")
    _known(item["group"], GROUPS, "ledger group")
    _known(item["cohort"], COHORTS, "ledger cohort")
    _known(item["status"], ("OPEN", "CLOSED", "PENDING", "UNKNOWN"), "ledger status")
    expected_group = signal["group"] if signal["group"] in GROUPS else "UNKNOWN"
    if item["group"] != expected_group or any(item[name] != signal[name] for name in ("grade", "score", "strategy_id", "rules_version")):
        _fail("ledger source provenance")
    if item["day"] != signal["timestamp"][:10]:
        _fail("ledger source day")
    expected_status = {"open": "OPEN", "closed": "CLOSED", "pending": "PENDING"}.get(signal["recorded_status"], "UNKNOWN")
    if item["status"] != expected_status:
        _fail("ledger source status")
    if signal["instrument_kind"] == "option":
        expected_cohort = "blocked-counterfactual" if signal["blocked"] is True else "unblocked-recorded"
        expected_time = signal["timestamp"][11:16] if signal["timestamp_precision"] == "minute" else None
        if (item["cohort"] != expected_cohort or item["quantity"] != signal["lot_size"]
                or item["entry"] != signal["option_entry"] or item["stop"] != signal["option_stop"]
                or item["entry_day"] != item["day"] or item["signal_time"] != expected_time
                or item["exit"] != (signal["option_exit"] if item["status"] == "CLOSED" else None)):
            _fail("option ledger versus recorded fields")
    else:
        expected_cohort = "unknown" if item["status"] == "PENDING" else "unblocked-recorded"
        expected_qty = None if item["status"] == "PENDING" or signal["quantity"] not in (None, 10) else 10
        if item["cohort"] != expected_cohort or item["quantity"] != expected_qty:
            _fail("swing ledger versus recorded fields")
    _date_only(item["day"], "ledger day")
    _date_only(item["entry_day"], "ledger entry day", optional=True)
    _date_only(item["exit_day"], "ledger exit day", optional=True)
    _hhmm(item["signal_time"], "signal time")
    _hhmm(item["exit_time"], "exit time")
    _int(item["quantity"], "ledger quantity", optional=True, minimum=1)
    for name in ("entry", "exit", "stop", "fees", "slippage", "time_in_trade_minutes", "mfe", "mae"):
        _number(item[name], name, minimum=0)
    for name in ("gross_pnl", "net_pnl", "net_r"):
        _number(item[name], name)
    _number(item["score"], "score", minimum=0, maximum=100)
    for name in ("grade", "strategy_id", "rules_version"):
        _text(item[name], name, optional=True)
    _known(item["model"], ("option-paper-0.5pct-per-side", "equity-unverified-costs"), "ledger model")
    _known(item["net_basis"], ("modeled_same_session_option_premium",), "net basis", nullable=True)
    _known(item["cost_coverage"], ("FULL", "MISSING", "NOT_APPLICABLE"), "cost coverage")
    _known(item["missing_reason"], (
        "not_closed", "cross_session_exit", "invalid_exit_time", "unknown_option_group",
        "candidate_not_entered", "invalid_swing_dates", "missing_or_invalid_swing_premium_qty",
        "invalid_calculation", "equity_cost_model_unavailable", "unsupported_slippage",
        "invalid_close_timestamp", "unknown_side", "unknown_symbol", "missing_or_invalid_premium_lot",
        "missing_or_invalid_option_risk", "expired_contract", "unknown_index_lot", "lot_mismatch",
        "invalid_cost_input",
    ), "missing reason", nullable=True)
    if (item["net_pnl"] is None) != (item["missing_reason"] is not None):
        _fail("missing reason availability")
    if (item["net_pnl"] is None) != (item["net_basis"] is None):
        _fail("net basis availability")
    if (item["net_pnl"] is not None) != (item["cost_coverage"] == "FULL"):
        _fail("cost coverage")
    if signal["instrument_kind"] == "equity_swing" and item["model"] != "equity-unverified-costs":
        _fail("equity model")
    if signal["instrument_kind"] == "option" and item["model"] != "option-paper-0.5pct-per-side":
        _fail("option model")
    if item["net_pnl"] is not None:
        if item["status"] != "CLOSED" or signal["instrument_kind"] != "option" or item["entry_day"] != item["exit_day"]:
            _fail("non-closed or equity net P&L")
        if any(item[name] is None for name in ("gross_pnl", "fees", "slippage", "quantity", "entry", "exit", "exit_day")):
            _fail("net P&L inputs")
        entry, exit_, stop, quantity = (item[name] for name in ("entry", "exit", "stop", "quantity"))
        if entry <= 0 or stop is None or not 0 <= stop < entry:
            _fail("option risk inputs")
        paid, received = entry * 1.005, exit_ * 0.995
        gross = (exit_ - entry) * quantity
        slipped = (received - paid) * quantity
        try:
            day = date.fromisoformat(item["entry_day"])
            expiry = date.fromisoformat(signal["option_expiry"])
            known_lot = lot_size(item["symbol"], expiry)
            if expiry < day or (item["group"] == "INDEX" and known_lot is None) or (known_lot is not None and known_lot != quantity):
                _fail("option expiry or lot provenance")
            started = datetime.strptime(item["signal_time"], "%H:%M")
            ended = datetime.strptime(item["exit_time"], "%H:%M")
            elapsed = (ended - started).total_seconds() / 60
            if elapsed < 0 or item["time_in_trade_minutes"] != elapsed:
                _fail("option exit ordering")
            fees = opt_charges(paid, received, quantity, day, symbol=item["symbol"])
        except (ValueError, TypeError, OverflowError) as exc:
            raise StagingSnapshotError("invalid staged option costs") from exc
        net = slipped - fees
        expected = {"gross_pnl": gross, "fees": fees, "slippage": gross - slipped,
                    "net_pnl": net, "net_r": net / ((entry - stop) * quantity)}
        if any(item[name] is None or not math.isclose(value, item[name], abs_tol=1e-6, rel_tol=1e-10)
               for name, value in expected.items()):
            _fail("net P&L reconciliation")
    elif item["net_r"] is not None:
        _fail("net R without net P&L")


def _rollup(ledger: Mapping[str, dict]) -> tuple[dict[str, int], list[dict[str, Any]]]:
    """Reconcile separately by group/cohort/model with exact D1 ledger accounting."""
    rows = reconcile_totals(ledger)
    counts = {
        "signals": len(ledger),
        "closed": sum(row["closed"] for row in rows),
        "open": sum(row["open"] for row in rows),
        "pending": sum(row["pending"] for row in rows),
        "unknown": sum(row["unknown"] for row in rows),
        "with_net": sum(row["priced_closed"] for row in rows),
    }
    return counts, rows


def source_freshness(observed_at: str | None, *, now: datetime, force_stale: bool = False) -> str:
    """Return source age class from supplied observation time, not generation time."""
    stamp = _stamp(now, "check time")
    if observed_at is None:
        return "stale" if force_stale else "unknown"
    source = _stamp(observed_at, "source observation time")
    assert stamp is not None and source is not None
    age = (_when(stamp) - _when(source)).total_seconds()
    if age < 0:
        return "unavailable"
    return "stale" if force_stale or age > STALE_AFTER_MINUTES * 60 else "current"


def build_staging_snapshot(
    options: Mapping[str, Mapping[str, Any]], swing: Mapping[str, Any] | None = None,
    *, generated_at: datetime, source_observed_at: datetime | None = None,
    health: Mapping[str, Any] | None = None,
    source_time_basis: str = "explicit_observation",
    operations: dict[str, Any] | None = None, index_checks: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build and validate an independent staging-only signal/ledger contract."""
    generated = _stamp(generated_at, "generated_at")
    assert generated is not None
    observed = _stamp(source_observed_at, "source_observed_at", optional=True)
    freshness = source_freshness(observed, now=generated_at)
    if freshness == "unavailable":
        _fail("future source observation")
    signals = project_paper_signals(options, swing)
    ledger = build_paper_ledger(options, swing)
    counts, rows = _rollup(ledger)
    payload = {
        "schema_version": SCHEMA_VERSION, "contract_version": CONTRACT_VERSION,
        "generated_at": generated, "source_observed_at": observed,
        "source_id": _digest({"signals": signals, "ledger": ledger}),
        "source_freshness_at_build": freshness,
        "source_time_basis": source_time_basis if observed is not None else "unavailable",
        "health": _public_health(health, generated_at=generated), "operations": operations,
        "index_checks": index_checks,
        "signals": signals, "ledger": ledger, "counts": counts, "reconciliation": rows,
    }
    payload["content_sha256"] = _digest(payload)
    validate_staging_snapshot(payload)
    return payload


def validate_staging_snapshot(snapshot: object) -> None:
    """Check all allowlists, identity, timestamp, ledger reconciliation and full checksum."""
    data = _object(snapshot, TOP_FIELDS, "top-level fields")
    if type(data["schema_version"]) is not int or data["schema_version"] != SCHEMA_VERSION or data["contract_version"] != CONTRACT_VERSION:
        _fail("version")
    _canonical_timestamp(data["generated_at"], "generated_at")
    _canonical_timestamp(data["source_observed_at"], "source_observed_at", optional=True)
    _known(data["source_time_basis"], ("explicit_observation", "matched_legacy_snapshot", "unavailable"), "source time basis")
    if (data["source_observed_at"] is None) != (data["source_time_basis"] == "unavailable"):
        _fail("source time basis")
    freshness = source_freshness(data["source_observed_at"], now=_when(data["generated_at"]))
    if freshness == "unavailable" or freshness != data["source_freshness_at_build"]:
        _fail("source freshness")
    _validate_health(data["health"], data["generated_at"])
    if data["operations"] is not None:
        try:
            validate_operations(data["operations"], generated_at=_when(data["generated_at"]))
        except (ValueError, TypeError, OverflowError) as exc:
            raise StagingSnapshotError("invalid staging operations health") from exc
    if data["index_checks"] is not None:
        try:
            validate_index_checks(data["index_checks"], generated_at=_when(data["generated_at"]))
        except (ValueError, TypeError, OverflowError) as exc:
            raise StagingSnapshotError("invalid staging index checks") from exc
    signals, ledger = data["signals"], data["ledger"]
    if not isinstance(signals, dict) or not isinstance(ledger, dict) or set(signals) != set(ledger):
        _fail("signal/ledger identity set")
    for key, item in signals.items():
        _text(key, "signal key", limit=128)
        _validate_signal(item, key)
        _validate_ledger(ledger[key], key, item)
    counts, rows = _rollup(ledger)
    if canonical_staging_json(counts) != canonical_staging_json(data["counts"]) or canonical_staging_json(rows) != canonical_staging_json(data["reconciliation"]):
        _fail("counts or ledger totals")
    expected_source = _digest({"signals": signals, "ledger": ledger})
    if data["source_id"] != expected_source:
        _fail("source identity")
    checksum = data["content_sha256"]
    if not isinstance(checksum, str) or not _HASH.fullmatch(checksum):
        _fail("checksum format")
    if checksum != _digest({key: value for key, value in data.items() if key != "content_sha256"}):
        _fail("checksum mismatch")


def _decode(payload: bytes) -> dict:
    def pairs(items: list[tuple[str, Any]]) -> dict:
        out = {}
        for key, item in items:
            if key in out:
                raise StagingSnapshotError("duplicate JSON field")
            out[key] = item
        return out

    try:
        value = json.loads(payload, object_pairs_hook=pairs)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise StagingSnapshotError("invalid source JSON") from exc
    if not isinstance(value, dict):
        _fail("JSON source")
    return value


def _legacy_observation(
    options: Mapping[str, Mapping[str, Any]], swing: Mapping[str, Any] | None, raw: dict,
) -> datetime | None:
    """Compare the complete public legacy projection; do not trust mismatched stamps."""
    from .snapshot import build_snapshot, validate_snapshot
    try:
        validate_snapshot(raw)
        candidate = build_snapshot(
            options, rules_version=raw["rules_version"], generated_at=raw["generated_at"],
            sequence=int(raw["snapshot_id"].rsplit("|", 1)[1]), swing_state=swing,
        )
        fields = ("signals", "trades", "blocked_signals", "swing", "counts")
        if any(field not in raw or raw[field] != candidate[field] for field in fields):
            return None
        return _when(raw["generated_at"].replace("Z", "+00:00"))
    except (ValueError, TypeError, KeyError, OverflowError):
        return None


def build_from_files(
    options_path: Path, *, generated_at: datetime, swing_path: Path | None = None,
    health_path: Path | None = None, source_observed_at: datetime | None = None,
    legacy_snapshot_path: Path | None = None, operations_path: Path | None = None,
    index_checks_path: Path | None = None,
) -> dict[str, Any]:
    """Read explicit source files; reject changes detected while building."""
    if source_observed_at is not None and legacy_snapshot_path is not None:
        raise StagingSnapshotError("provide an explicit source time or legacy snapshot, not both")
    paths = [path for path in (options_path, swing_path, health_path, legacy_snapshot_path, operations_path) if path is not None]
    before = {path: path.read_bytes() for path in paths}
    index_checks = None
    if index_checks_path is not None:
        try:
            check_bytes = index_checks_path.read_bytes()
            before[index_checks_path] = check_bytes
            paths.append(index_checks_path)
            index_checks = project_index_checks(_decode(check_bytes), generated_at=generated_at)
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            index_checks = None
    options = _decode(before[options_path])
    swing = _decode(before[swing_path]) if swing_path is not None else None
    time_basis = "explicit_observation"
    health = _decode(before[health_path]) if health_path is not None else None
    operations = None
    if operations_path is not None:
        try:
            candidate = _decode(before[operations_path])
            validate_operations(candidate, generated_at=generated_at)
            operations = candidate
        except (StagingSnapshotError, ValueError, TypeError, OverflowError, RecursionError):
            # Operations-only failure cannot erase a valid ledger. Do not expose
            # invalid raw metadata; display explicit unavailable instead.
            operations = None
    if legacy_snapshot_path is not None:
        # An invalid/mismatching legacy file is never evidence of source time.
        try:
            raw = _decode(before[legacy_snapshot_path])
        except StagingSnapshotError:
            raw = {}
        source_observed_at = _legacy_observation(options, swing, raw)
        time_basis = "matched_legacy_snapshot"
        # A matched legacy snapshot can supply historical health when the
        # new cycle-health file is unavailable, but never current freshness.
        if health is None and source_observed_at is not None:
            source_statuses = raw.get("health") or {}
            source_checks = raw.get("feeds") or {}
            health = {
                "cycle_finished_at": raw["generated_at"], "last_scan_at": None,
                "market_closed": True if all(source_statuses.get(name) == "market_closed" for name in FEED_NAMES if name != "SWING") else None,
                "components": {},
                "sources": {name: {
                    "status": source_statuses.get(name, "unavailable"),
                    "last_recorded_check": source_checks.get(name),
                    "last_good_check": source_checks.get(name) if source_statuses.get(name) == "ok" else None,
                    "stale_fallback": False,
                } for name in FEED_NAMES},
            }
    result = build_staging_snapshot(
        options, swing, generated_at=generated_at, source_observed_at=source_observed_at,
        health=health, operations=operations, index_checks=index_checks,
        source_time_basis=time_basis,
    )
    if any(path.read_bytes() != before[path] for path in paths):
        raise StagingSnapshotError("source files changed during staging build")
    return result


def read_staging_snapshot(path: Path) -> dict[str, Any]:
    """Load a validated staging file; invalid/missing data never becomes zero."""
    data = _decode(path.read_bytes())
    validate_staging_snapshot(data)
    return data



def read_staging_for_display(
    path: Path, *, now: datetime, previous_good: Path | None = None,
) -> dict[str, Any]:
    """Read a stage file, optionally a separate validated prior stage, never repair it."""
    checked = _stamp(now, "display time")
    assert checked is not None

    def read(candidate: Path) -> dict | None:
        try:
            value = read_staging_snapshot(candidate)
            return value if _when(value["generated_at"]) <= _when(checked) else None
        except (StagingSnapshotError, OSError, ValueError, TypeError, OverflowError, RecursionError):
            return None

    primary = read(path)
    if primary is not None:
        status = source_freshness(primary["source_observed_at"], now=now)
        return {"snapshot": primary, "status": status, "reason": None, "fallback_used": False}
    fallback = read(previous_good) if previous_good is not None else None
    if fallback is None:
        return {"snapshot": None, "status": "unavailable", "reason": "staging_snapshot_invalid_or_missing",
                "fallback_used": False}
    return {"snapshot": fallback, "status": "stale", "reason": "previous_good_staging_fallback",
            "fallback_used": True}


def write_staging_snapshot(path: Path, snapshot: Mapping[str, Any]) -> None:
    """Atomically write an explicitly named staging artifact, never the live file."""
    if path.name != "staging_snapshot.json" or path.is_symlink():
        raise StagingSnapshotError("destination must be staging_snapshot.json, not a live file")
    validate_staging_snapshot(snapshot)
    payload = (canonical_staging_json(snapshot) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".staging_snapshot-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main(argv: list[str] | None = None) -> int:
    """Build one manually requested staging artifact; do not publish or run a scan."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--options", required=True, type=Path)
    parser.add_argument("--swing", type=Path)
    parser.add_argument("--health", type=Path)
    parser.add_argument("--operations", type=Path)
    parser.add_argument("--index-checks", type=Path)
    parser.add_argument("--legacy-snapshot", type=Path)
    parser.add_argument("--source-observed-at")
    parser.add_argument("--generated-at", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        snapshot = build_from_files(
            args.options, generated_at=datetime.fromisoformat(args.generated_at.replace("Z", "+00:00")),
            swing_path=args.swing, health_path=args.health, legacy_snapshot_path=args.legacy_snapshot, operations_path=args.operations, index_checks_path=args.index_checks,
            source_observed_at=(datetime.fromisoformat(args.source_observed_at.replace("Z", "+00:00"))
                                if args.source_observed_at is not None else None),
        )
        inputs = [p for p in (args.options, args.swing, args.health, args.legacy_snapshot, args.operations, args.index_checks) if p is not None]
        if args.output.resolve() in {p.resolve() for p in inputs}:
            raise StagingSnapshotError("destination overlaps a source file")
        write_staging_snapshot(args.output, snapshot)
    except (ValueError, TypeError, OSError, OverflowError):
        parser.exit(1, "Staging snapshot build failed; inputs were not modified.\n")
    print(snapshot["source_id"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
