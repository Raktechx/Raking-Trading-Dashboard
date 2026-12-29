"""Two-contract read-only BSE exchange comparison. No admission or repair.

Public BSE FO UDiFF final file was retrieved manually for 2024-10-04:
https://www.bseindia.com/download/BhavCopy/Derivative/BhavCopy_BSE_FO_0_0_0_20241004_F_0000.CSV
SHA256 8cb331494571726fec76439dbd2b66dc91d238d8e3678ca83ed74db3e2130c9f.
Both exact first-cohort CE/PE contract rows matched date, exchange, ID,
expiry, strike, option side and lot and had positive traded quantity.
Only digests of official comparison values are retained; no prices,
contract keys, dates from provider data or candle rows are emitted.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
import hashlib
import json
import os
from urllib.parse import quote

from .backtest_bse_rejected_diagnostic import (
    BASE_BLOB, PINS, ROOT, select_probes, uniform_session_open,
)
from .backtest_index_clock_conflict_diagnostic import conflict_summary, pinned_json
from .backtest_download_batch import require_frozen_index
from .backtest_download_provider import Provider, ProviderError

CONTROL_DATE = date(2024, 10, 4)
MAX_CALLS = 4
# Digests of canonical numeric strings; actual BSE traded close, not settlement.
CONTROL = {
    "CE": ("1589041cf3b063c5eb30e20fc93a7be7c5b99a3d028aef635841d268fb223e49",
           "3914f2c167cd3bc916a9751d0f4ffb3cc9191d5fc47f217162009ee1de87eee2",
           "a37bbbb0764cc5bf8d8c251cb1c95e3d2e142934792916ccb362ceb5902d9f0b"),
    "PE": ("98dabfb3974b7517644adb1c0d53ffca49441931efb410943aee99157100ae4c",
           "6757497cdeedddf0412bcad0b7edc90e7de51d5915c4306b32078fdb8b48caf6",
           "a37bbbb0764cc5bf8d8c251cb1c95e3d2e142934792916ccb362ceb5902d9f0b"),
}


def digest(values):
    numbers = []
    for value in values:
        n = Decimal(str(value))
        if not n.is_finite():
            raise ValueError("invalid comparison value")
        numbers.append(format(n.normalize(), "f") if n else "0")
    return hashlib.sha256(json.dumps(numbers, separators=(",", ":")).encode()).hexdigest()


def select_pairs(store):
    # Reuse the full #200 pinned population check (eight batch/plan pins);
    # only the first two contracts, with an independently verified traded date.
    probes = select_probes(store)[:2]
    n, blob, _, _, _, _, _, chosen = PINS[0]
    batch = pinned_json(store, f"{ROOT}/batches/{n:07d}/manifest.json", blob)
    pairs = []
    for (cohort, side, tail), (position, expected_side, _) in zip(probes, chosen):
        original = batch["entries"][position]["task"]
        if (cohort != 0 or side != expected_side or side not in CONTROL
                or dict(original, start=tail["start"]) != tail
                or date.fromisoformat(original["expiry"]) != CONTROL_DATE
                or date.fromisoformat(original["end"]) != CONTROL_DATE
                or not 28 <= (CONTROL_DATE - date.fromisoformat(original["start"])).days <= 3660):
            raise ValueError("control sample mismatch")
        pairs.append((side, tail, original))
    if len(pairs) != 2 or {p[0] for p in pairs} != set(CONTROL):
        raise ValueError("control population mismatch")
    return pairs


def path_for(task):
    return (f"/v2/expired-instruments/historical-candle/{quote(task['key'], safe='')}"
            f"/day/{task['end']}/{task['start']}")


def observed(provider, task, expected):
    try:
        data = provider._api_data(path_for(task))
    except ProviderError as exc:
        if exc.fatal or exc.retryable or exc.code not in (
                "provider_date_range_rejected", "instrument_unavailable"):
            raise
        return {"status": exc.code, "rows": 0, "clock_pass": False}, {}
    start, end = (date.fromisoformat(task[k]) for k in ("start", "end"))
    if not isinstance(data, dict):
        raise ValueError("invalid control response")
    rows = data.get("candles")
    summary = conflict_summary(rows, start, end)  # max 500, strict shape
    result = {"status": "response" if rows else "empty", "rows": len(rows),
              "clock_pass": uniform_session_open(summary),
              "invalid_timestamps": summary["invalid_timestamp_count"],
              "outside": summary["outside_requested_date_count"],
              "duplicate_local_dates": summary["duplicate_local_date_count"],
              "unsupported_clocks": summary["unsupported_clock_row_count"]}
    if not result["clock_pass"]:
        return result, {}
    # Research-only validation using the existing normalizer; no writer and
    # no modification of fetch's NSE-only admission policy.
    try:
        normalized = Provider._normalize(rows, start, end, "day",
                                         admit_session_open=True)
    except ProviderError as exc:
        if exc.fatal or exc.retryable:
            raise
        result["status"] = "invalid_candle_values"
        return result, {}
    keyed = {r["timestamp"][:10]: r for r in normalized}
    if len(keyed) != len(rows):
        raise ValueError("control duplicate date")
    control = keyed.get(CONTROL_DATE.isoformat())
    result["control_date_present"] = control is not None
    if control is not None:
        price, volume, oi = expected
        result["ohlc_equal"] = digest([control[k] for k in ("open", "high", "low", "close")]) == price
        result["volume_equal"] = digest([control["volume"]]) == volume
        result["oi_equal"] = (None if control["oi"] is None else digest([control["oi"]]) == oi)
    return result, keyed


def run_control(store, provider_class, token):
    store.require_marker(same_run=True)
    require_frozen_index(store)
    pairs = select_pairs(store)
    expected_paths = [path_for(task) for _, tail, original in pairs for task in (tail, original)]
    if len(set(expected_paths)) != MAX_CALLS:
        raise ValueError("control request duplication")

    class ControlProvider(provider_class):
        logical_calls = 0

        def _api_data(self, path, params=None):
            if (params is not None or self.logical_calls >= MAX_CALLS
                    or path != expected_paths[self.logical_calls]):
                raise ValueError("control call bound")
            self.logical_calls += 1
            return super()._api_data(path, params=params)

    provider = ControlProvider(token)
    results = []
    for side, tail, original in pairs:
        store.require_marker(same_run=True)
        a, short = observed(provider, tail, CONTROL[side])
        store.require_marker(same_run=True)
        b, whole = observed(provider, original, CONTROL[side])
        overlap = set(short) & set(whole)
        both_valid = bool(short) and bool(whole)
        conflicts = sum(short[d] != whole[d] for d in overlap)
        extra_inside = sum(d >= tail["start"] for d in set(whole) - set(short))
        pair_pass = (both_valid and len(overlap) == len(short) and conflicts == 0
                     and extra_inside == 0 and a.get("ohlc_equal") is True
                     and b.get("ohlc_equal") is True)
        results.append(dict(side=side, tail=a, original=b,
                            matched_dates=len(overlap), tail_only=len(set(short)-set(whole)),
                            original_only_before_tail=sum(d < tail["start"] for d in set(whole)-set(short)),
                            original_only_in_tail=extra_inside, overlap_conflicts=conflicts,
                            sampled_ohlc_and_overlap_pass=bool(pair_pass)))
    store.require_marker(same_run=True)
    pinned_json(store, f"{ROOT}/manifest.json", BASE_BLOB)
    require_frozen_index(store)
    if provider.logical_calls != MAX_CALLS:
        raise ValueError("control did not complete")
    return dict(logical_gets=provider.logical_calls, pairs=results,
                sampled_ohlc_and_overlap_gate_pass=all(r["sampled_ohlc_and_overlap_pass"] for r in results))


def main():
    if (os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or os.environ.get("GITHUB_REF") != "refs/heads/main"
            or os.environ.get("GITHUB_REPOSITORY", "").lower()
            != "raktechx/raking-trading-dashboard"):
        print("FAIL: diagnostic workflow required")
        return 1
    try:
        from .backtest_private_store import PrivateStore
        token = os.environ.get("UPSTOX_ANALYTICS_TOKEN") or os.environ.get("UPSTOX_ACCESS_TOKEN")
        if not token:
            print("FAIL: provider credential unavailable")
            return 1
        store = PrivateStore(os.environ.get("DATA_REPO_TOKEN"))
        output = run_control(store, Provider, token)
        print(json.dumps({"diagnostic": "bse_exchange_control_v1", **output}, sort_keys=True))
        return 0
    except Exception:
        print("FAIL: bounded BSE exchange control unavailable")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
