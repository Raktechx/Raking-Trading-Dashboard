"""Bounded BSE/SENSEX daily clock diagnostic; no market-data persistence."""
from __future__ import annotations

from datetime import timedelta
import json
import os

from .backtest_download import stable
from .backtest_download_provider import Provider, ProviderError, _make_task, REQUEST_FLOOR
from .backtest_index_recovery import BASE_UNIVERSE
from .backtest_timestamp_diagnostic import timestamp_summary

UNIVERSE_PATH = "backtest-data/v1/index_options/universe.json"


def run_probe(store, provider_class, token):
    """Inspect at most one discovered expiry, one catalog and two daily responses."""
    store.require_marker(same_run=True)
    u = store.read_json(UNIVERSE_PATH)
    if not isinstance(u, dict) or stable(u.get("universe")) != BASE_UNIVERSE:
        raise ValueError("invalid frozen index universe")
    identities = [x for x in u["universe"] if x.get("symbol") == "SENSEX"]
    if (len(identities) != 1 or identities[0].get("key") != "BSE_INDEX|SENSEX"
            or identities[0].get("kind") != "index"):
        raise ValueError("invalid BSE universe identity")
    identity = identities[0]

    class Probe(provider_class):
        observed = None

        def _normalize(self, rows, start, end, interval, *, admit_session_open=False):
            if interval != "day" or admit_session_open or self.observed is not None:
                raise ValueError("unexpected probe call")
            self.observed = timestamp_summary(rows, start, end)
            return []

    p = Probe(token)
    summary = dict(discovery_status="ok", expiry_count=0, valid_ce=0, valid_pe=0,
                   invalid_contract_count=0, probes=[])
    try:
        expiries = [d for d in p._get_expiries(identity["key"]) if REQUEST_FLOOR <= d < p.today]
    except ProviderError as e:
        if e.fatal or e.retryable or e.code != "instrument_unavailable":
            raise
        summary["discovery_status"] = "expiries_unavailable"
        store.require_marker(same_run=True)
        return summary
    summary["expiry_count"] = len(expiries)
    if not expiries:
        summary["discovery_status"] = "no_expiries_observed"
        store.require_marker(same_run=True)
        return summary
    expiry = max(expiries)
    try:
        catalog = p._expired_contract_catalog("option", identity["key"], expiry)
    except ProviderError as e:
        if e.fatal or e.retryable or e.code != "instrument_unavailable":
            raise
        summary["discovery_status"] = "catalog_unavailable"
        store.require_marker(same_run=True)
        return summary
    by_key = {}
    for row in catalog:
        try:
            contract = p._contract(row, identity, expired=True, expected=("CE", "PE"), expiry=expiry)
        except ProviderError as e:
            if e.fatal or e.retryable:
                raise
            summary["invalid_contract_count"] += 1
            continue
        key = contract["key"]
        if key in by_key and by_key[key] != contract:
            raise ValueError("conflicting contract metadata")
        by_key[key] = contract
    for side in ("CE", "PE"):
        choices = sorted((c for c in by_key.values() if c["option_type"] == side),
                         key=lambda c: (c["strike"], c["key"]))
        summary["valid_" + side.lower()] = len(choices)
        if not choices:
            continue
        # Freeze deterministic catalog-median selection, not an inferred ATM.
        c = choices[len(choices) // 2]
        task = _make_task("index_options", c, max(REQUEST_FLOOR, expiry - timedelta(days=27)),
                          expiry, "day", source="upstox_expired_v2")
        p.observed = None
        try:
            p.fetch(task)
        except ProviderError as e:
            if e.fatal or e.retryable or e.code != "instrument_unavailable":
                raise
            summary["probes"].append(dict(side=side, status="instrument_unavailable"))
            continue
        if p.observed is None:
            raise ValueError("probe response missing")
        summary["probes"].append(dict(side=side, status="response", **p.observed))
    store.require_marker(same_run=True)
    return summary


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
        result = run_probe(store, Provider, token)
        print(json.dumps({"diagnostic":"bse_expired_daily_timestamp", **result}, sort_keys=True))
        return 0
    except Exception:
        print("FAIL: BSE diagnostic unavailable")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
