"""Offline-only prospective variant journal. No production paths are imported.

It records externally observed evidence, never generates alerts, orders, or
signals. Promotion eligibility means a human may review, not auto-promotion.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, time
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
from typing import Any, Iterator, Mapping
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
FAMILIES = frozenset({"opening_range", "vwap_ema", "expiry_day", "atm_strike", "swing"})
SLIPPAGE_CASES = ("0", "0.5", "1")
MIN_SESSIONS = 10
MIN_CLOSED = 20


class ShadowError(RuntimeError):
    """Invalid, conflicting, unavailable or corrupt shadow evidence."""


def _now() -> datetime:
    return datetime.now(IST)


def _stamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ShadowError("Timestamp must be ISO 8601")
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ShadowError("Invalid timestamp") from exc
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ShadowError("Timestamp must be timezone-aware")
    return stamp.astimezone(IST)


def _hash(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ShadowError("Source/spec/trade identity must be a SHA-256 digest")
    return value


def _variant(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value):
        raise ShadowError("Invalid shadow variant identifier")
    return value


def _finite(value: Any) -> bool:
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


def _canonical(record: Mapping[str, Any]) -> bytes:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _digest(record: Mapping[str, Any]) -> str:
    return hashlib.sha256(_canonical(record)).hexdigest()


def _shape(record: dict[str, Any], seen: dict[str, dict], now: datetime) -> str:
    """Validate immutable schema, dates, preregistration and prospective capture."""
    event = record.get("shadow_event")
    variant = _variant(record.get("shadow_variant"))
    received = _stamp(record.get("shadow_received_at"))
    if received > now:
        raise ShadowError("Future receipt")
    registration_key = "registration:" + variant
    if event == "registration":
        if set(record) != {"shadow_event", "shadow_variant", "shadow_received_at",
                           "shadow_family", "shadow_spec_sha256"} or record["shadow_family"] not in FAMILIES:
            raise ShadowError("Invalid registration")
        _hash(record["shadow_spec_sha256"])
        return registration_key

    if event == "coverage":
        expected_coverage = {"shadow_event", "shadow_variant", "shadow_received_at", "shadow_session",
                             "shadow_coverage", "shadow_observed_count", "shadow_unobserved_count",
                             "shadow_source_sha256"}
        if set(record) != expected_coverage:
            raise ShadowError("Invalid coverage shape")
        registered = seen.get(registration_key)
        if not registered or _stamp(registered["shadow_received_at"]) >= datetime.combine(received.date(), time(9, 15), IST):
            raise ShadowError("Variant must be registered before the session")
        if received.weekday() >= 5 or record["shadow_session"] != received.date().isoformat():
            raise ShadowError("Coverage must belong to current regular trading day")
        status, observed, unknown = (record[k] for k in
                                      ("shadow_coverage", "shadow_observed_count", "shadow_unobserved_count"))
        if status not in {"complete", "partial", "unobserved"} or type(observed) is not int or observed < 0:
            raise ShadowError("Invalid coverage counts")
        if unknown is not None and (type(unknown) is not int or unknown < 0):
            raise ShadowError("Invalid unobserved count")
        if status == "complete" and unknown != 0:
            raise ShadowError("Complete coverage requires zero unobserved records")
        if status == "partial" and (unknown is None or unknown == 0):
            raise ShadowError("Partial coverage requires a positive missing count")
        evidence = record["shadow_source_sha256"]
        if status == "unobserved":
            if observed != 0 or unknown is not None or evidence is not None:
                raise ShadowError("Absent source cannot establish counts")
        else:
            _hash(evidence)
        identity = {k: v for k, v in record.items() if k != "shadow_received_at"}
        return "coverage:" + _digest(identity)

    expected = {"shadow_event", "shadow_variant", "shadow_received_at", "shadow_observed_at",
                "shadow_session", "shadow_source", "shadow_source_sha256"}
    if event == "closed_trade":
        expected |= {"shadow_trade_id", "shadow_net_pnl", "shadow_cost_evidence_sha256"}
    if event not in {"closed_trade", "session"} or set(record) != expected:
        raise ShadowError("Invalid observation shape")
    registered = seen.get(registration_key)
    if not registered:
        raise ShadowError("Variant must be preregistered")
    observed = _stamp(record["shadow_observed_at"])
    if observed > received or observed < _stamp(registered["shadow_received_at"]):
        raise ShadowError("Future or pre-registration observation")
    if _stamp(registered["shadow_received_at"]) >= datetime.combine(observed.date(), time(9, 15), IST):
        raise ShadowError("Variant must be registered before the observed session")
    if observed.date() != received.date() or record["shadow_session"] != observed.date().isoformat():
        raise ShadowError("No retrospective/session backfill")
    if observed.weekday() >= 5:
        raise ShadowError("Weekend is not a regular trading session")
    if record["shadow_source"] not in {"observed_market_bars", "observed_quote", "observed_session_report"}:
        raise ShadowError("Source must identify prospective observation evidence")
    _hash(record["shadow_source_sha256"])
    day = record["shadow_session"]
    if event == "session":
        if record["shadow_source"] != "observed_session_report" or observed.time() < time(15, 30):
            raise ShadowError("Session record requires an observed day-close report")
        return f"session:{variant}:{day}"
    if record["shadow_source"] == "observed_session_report":
        raise ShadowError("Trade must reference observed bars or quote evidence")
    _hash(record["shadow_trade_id"])
    values = record["shadow_net_pnl"]
    if not isinstance(values, dict) or set(values) != set(SLIPPAGE_CASES):
        raise ShadowError("Net evidence must enumerate all slippage cases")
    if any(v is not None and not _finite(v) for v in values.values()):
        raise ShadowError("Non-finite P&L is not evidence")
    if all(v is not None for v in values.values()) and not (values["0"] >= values["0.5"] >= values["1"]):
        raise ShadowError("Net evidence must not improve with more slippage")
    cost_hash = record["shadow_cost_evidence_sha256"]
    if cost_hash is not None:
        _hash(cost_hash)
    if any(v is not None for v in values.values()) and cost_hash is None:
        raise ShadowError("Net amounts require cost evidence")
    return f"trade:{variant}:{record['shadow_trade_id']}"


def _read(path: Path, now: datetime) -> dict[str, dict]:
    if not path.exists():
        return {}
    seen: dict[str, dict] = {}
    try:
        data = path.read_bytes()
        if data and not data.endswith(b"\n"):
            raise ShadowError("Incomplete shadow journal line")
        for line in data.splitlines():
            envelope = json.loads(line)
            if set(envelope) != {"record", "sha256"}:
                raise ShadowError("Invalid envelope")
            record = envelope["record"]
            if not isinstance(record, dict) or envelope["sha256"] != _digest(record):
                raise ShadowError("Shadow journal checksum mismatch")
            key = _shape(record, seen, now)
            if key in seen:
                raise ShadowError("Duplicate ledger identity")
            seen[key] = record
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ShadowError("Corrupt shadow journal") from exc
    return seen


@contextmanager
def _lock(path: Path) -> Iterator[None]:
    """Portable exclusive lock directory: fail closed on contention/crash."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = Path(str(path) + ".lock")
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise ShadowError("Shadow journal busy; retry only after lock is released") from exc
    try:
        yield
    finally:
        lock.rmdir()


def _append_batch(path: Path, payloads: list[dict[str, Any]], *, variant: str | None = None,
                  spec_sha256: str | None = None) -> int:
    """Validate a whole batch before appending, under one exclusive lock."""
    with _lock(path):
        now = _now()
        seen = _read(path, now)
        if variant is not None:
            registered = seen.get("registration:" + _variant(variant))
            if not registered or (spec_sha256 is not None and registered["shadow_spec_sha256"] != _hash(spec_sha256)):
                raise ShadowError("Source must match a preregistered variant")
        pending = []
        for payload in payloads:
            if any({k: v for k, v in old.items() if k != "shadow_received_at"} == payload for old in seen.values()):
                continue
            record = {**payload, "shadow_received_at": now.isoformat()}
            key = _shape(record, seen, now)
            if key in seen:
                raise ShadowError("Conflicting shadow identity; no overwrite")
            if variant is not None and record["shadow_variant"] != variant:
                raise ShadowError("Source variant mismatch")
            seen[key] = record
            pending.append(_canonical({"record": record, "sha256": _digest(record)}) + b"\n")
        if pending:
            with path.open("ab") as handle:
                handle.write(b"".join(pending))
                handle.flush()
                os.fsync(handle.fileno())
        return len(pending)


def _append(path: Path, payload: dict[str, Any]) -> bool:
    return bool(_append_batch(path, [payload]))


def append_daily_evidence(path: Path, *, variant: str, spec_sha256: str | None,
                          payloads: list[dict[str, Any]]) -> int:
    """Commit an already validated daily observation/coverage batch."""
    if not payloads or any(p.get("shadow_event") not in {"coverage", "session", "closed_trade"} for p in payloads):
        raise ShadowError("Daily evidence batch may not register a variant")
    return _append_batch(Path(path), payloads, variant=variant, spec_sha256=spec_sha256)


def register_variant(path: Path, *, variant: str, family: str, spec_sha256: str) -> bool:
    """Freeze a variant before observation; exact registration replay is harmless."""
    return _append(Path(path), {"shadow_event": "registration", "shadow_variant": variant,
                                 "shadow_family": family, "shadow_spec_sha256": spec_sha256})


def append_observed(
    path: Path, *, variant: str, event: str, observed_at: str, session: str,
    source: str, source_sha256: str, trade_id: str | None = None,
    net_pnl: dict[str, float | None] | None = None, cost_evidence_sha256: str | None = None,
) -> bool:
    """Record evidence on its actual receipt day; no past day backfills."""
    payload: dict[str, Any] = {"shadow_event": event, "shadow_variant": variant,
                               "shadow_observed_at": observed_at, "shadow_session": session,
                               "shadow_source": source, "shadow_source_sha256": source_sha256}
    if event == "closed_trade":
        payload.update(shadow_trade_id=trade_id, shadow_net_pnl=net_pnl,
                       shadow_cost_evidence_sha256=cost_evidence_sha256)
    elif trade_id is not None or net_pnl is not None or cost_evidence_sha256 is not None:
        raise ShadowError("Trade evidence only allowed on a closed trade")
    if event == "registration":
        raise ShadowError("Use register_variant")
    return _append(Path(path), payload)


def review_readiness(path: Path, variant: str) -> dict[str, Any]:
    """Check prospective coverage, complete net evidence and day-block CI.

    Returns only a review recommendation. Source digests identify evidence
    for independent audit; they are not a proof of market data authenticity.
    """
    _variant(variant)
    rows = [r for r in _read(Path(path), _now()).values() if r["shadow_variant"] == variant]
    sessions = {r["shadow_session"] for r in rows if r["shadow_event"] == "session"}
    trades = [r for r in rows if r["shadow_event"] == "closed_trade"]
    # Report strongest coverage actually recorded on each day. A missing
    # source retry cannot erase a previous complete observed report.
    coverage: dict[str, str] = {}
    priority = {"unobserved": 0, "partial": 1, "complete": 2}
    for row in rows:
        if row["shadow_event"] != "coverage":
            continue
        day, status = row["shadow_session"], row["shadow_coverage"]
        if priority[status] >= priority.get(coverage.get(day, ""), -1):
            coverage[day] = status
    reasons = []
    if not any(r["shadow_event"] == "registration" for r in rows):
        reasons.append("variant not registered")
    if len(sessions) < MIN_SESSIONS:
        reasons.append("fewer than 10 observed trading sessions")
    if len(trades) < MIN_CLOSED:
        reasons.append("fewer than 20 closed observations")
    if any(r["shadow_session"] not in sessions for r in trades):
        reasons.append("trade day lacks observed session report")
    if any(any(v is None for v in r["shadow_net_pnl"].values()) or
           r["shadow_cost_evidence_sha256"] is None for r in trades):
        reasons.append("incomplete net evidence")
    lower: dict[str, float] = {}
    if not reasons:
        dates = sorted(sessions)
        for case in SLIPPAGE_CASES:
            sums = [math.fsum(r["shadow_net_pnl"][case] for r in trades if r["shadow_session"] == d)
                    for d in dates]
            generator = random.Random(0)
            bootstrap = sorted(math.fsum(generator.choices(sums, k=len(sums))) / len(sums) for _ in range(2000))
            lower[case] = bootstrap[int(0.025 * len(bootstrap))]
        if any(v <= 0 for v in lower.values()):
            reasons.append("day-block 95% lower bound not positive at every slippage case")
    return {"shadow_variant": variant, "observed_sessions": len(sessions), "closed_observations": len(trades),
            "observed_coverage_by_session": dict(sorted(coverage.items())),
            "day_block_95_lower_net_per_session": lower, "ready_for_independent_review": not reasons,
            "promotion": "never_automatic", "reasons": reasons}
