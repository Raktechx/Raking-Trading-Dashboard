# Research option observation ledger

Schema v1 stores only **expected option-price requests** after the frozen study
eligibility process has selected a signal, expiry, contract, event and variant.
It does not count signals skipped before that point. Record those selection-stage
exclusions in a separate stage audit; do not mix them into the candle denominator.

Each JSONL line contains a canonical record and SHA-256 checksum. The event ID
is SHA-256 over the stable identity tuple:
study, run, symbol, signal day/time, side, expiry, strike, event type,
requested timestamp and variant ID. Outcome and returned data are deliberately
not part of identity: a replay with changed outcome/data is an integrity conflict,
not a second observation.

Terminal outcomes:
- `observed_exact`: actual timestamp equals requested timestamp.
- `observed_fallback_5m`: actual timestamp differs and positive fallback minutes
  are recorded.
- `no_bar_in_window`: request completed but no usable bar was found.
- `api_error`: request failed; store only a sanitized error class, never tokens,
  response bodies or account data.

The summary reports expected counts by event type and variant, with exact,
fallback, no-bar and API-error counts kept distinct. A percentage is meaningful
only for a fully frozen eligible population. This module does not infer expiry-
unavailable or contract-unavailable requests; those are selection-stage outcomes
and must be counted in a separate stage audit.

Writers use the repository's process/thread lock and append+fsync. Readers fail
closed on malformed, partial, unsupported-schema or checksum-invalid records.
Identical duplicate appends are no-ops; a stable identity with a changed payload
raises an integrity error.

This module is research-only and is not connected to scan, alert, order, sizing,
or live trading paths. Integration into stockfinal requires a separate adapter
that emits records at the frozen selection boundary and classifies the Upstox
lookup result without changing strategy behavior.
