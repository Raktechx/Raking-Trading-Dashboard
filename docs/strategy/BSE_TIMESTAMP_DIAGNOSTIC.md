# BSE/SENSEX expired daily timestamp diagnostic (#176)

Muse's independent review of #193 explicitly required resolving the remaining
BSE/SENSEX timestamp evidence or separately counting rejected BSE tasks before
ordinary index-option capture. The NSE diagnostic and recovery do not
establish BSE response semantics.

This proposed diagnostic is private-research only and **does not download
or retain any candles**, change normalization, accept another clock, change
capture cursors, skip BSE, modify strategy, or establish profitability.

- Only the existing manual, reviewed-main workflow, exact repository, same-run
  private marker and global lock. Select `diagnose_bse_index_options`, with
  verify_only=false, offset=0 **after independent review and merge approval**.
  Existing download and verify jobs skip the diagnostic. #193 repair remains
  unchanged; never dispatch concurrently.
- Validate the frozen three-index universe hash, exact SENSEX BSE_INDEX
  identity, and use provider's existing validated, paced GET-only calls.
  One expiry lookup, choose most recent discovered strictly past expiry;
  one contract catalog; validate existing provider metadata and deterministic
  median strike per CE/PE independently. These are test contracts, not an ATM
  inference or actual trading recommendation. At most two daily fetches,
  each covering the final ≤28 calendar days of the chosen expiry. Underlying
  provider's existing bounded retries still apply; no unbounded scan/fallback.
- Only aggregate expiry/catalog counts, fixed availability labels and CE/PE
  numeric timestamp pattern counts are printed. No dates, keys, raw prices,
  volume, OI, response body, raw artifact, or private market-data write.
  Empty/explicitly unavailable responses are inconclusive, not proof of
  historical absence. Authentication/rate limits or malformed replies fail
  closed.
- In particular, approval to run this probe is not approval to normalize
  BSE timestamps or resume ordinary capture. Compare observed local clock,
  number of valid/duplicate/out-of-window timestamps, and available source
  contract; if non-midnight evidence appears, narrowly review a separate fix
  and tests. If unavailable, explicitly document unresolved coverage rather
  than silently mark SENSEX complete. Existing #193 full repair verification
  must also finish before ordinary capture.

No new data source, credential, entitlement or account setting. No live orders.
