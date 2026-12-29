# Bounded stock-options speed candidate (#176)

**Research capture only; no deployment approval implied.** Explicit manual mode
`stock_options_fast_while_index_paused` is limited to the previously reviewed
stock-only frozen-index exception; normal mode stays at 600 tasks, 1.2 s
spacing. Both modes retain the same verified private-storage marker, frozen
SENSEX pins, immutable plans, 25-task atomic transactions, and single writer.
No change to trading, provider candle validation, account settings, tokens,
permissions, storage, deduplication or normal segment ordering.

The optional candidate uses an 1,800-task **ceiling**, not a promised batch size.
The existing 1,500-second soft budget and 35-minute job ceiling remain. Every
provider attempt (catalog, discovery, master, candles, network/transient retries)
counts toward a 1,700-attempt/run hard cap; 1.05 s serialized spacing gives
about 1,715 requests/30 min under continuous single-writer use, versus 1,500
at 1.2 s. This deliberately reserves ~285 requests/30 min versus the
[provider's documented 2,000/30 min cap](https://upstox.com/developer/api-documentation/rate-limiting/)
for other clients/boundary effects. The cap is not an account-global guarantee;
no competing downloaders or unmeasured large API workloads. Provider quotas
apply per API and user, and the first 429 must stop.

Why not 0.95 seconds/1800 guaranteed? 1800 × 0.95 s = 28.5 min before
network, discovery and storage, exceeding the existing 25-minute budget.
0.95 s alone allows ~1895 requests/30 min, leaving ~105 requests of headroom.
At 1.05 s the pacing-only ceiling in 25 min is ~1429 tasks if every task needs
one call. Actual throughput must be measured; repeated calls, timeouts and
publication overhead can reduce it.

On the first 429 the candidate latches a terminal error and reverts its
in-process spacing to 1.2 s without further requests. Do not resume until
the provider's rate-limit window and applicable Retry-After have elapsed;
if Retry-After is unknown do not assume it has elapsed. After cooldown use
the existing standard mode from the last durable checkpoint. On 401 or 403, stop without retry or immediate dispatch and verify authorized access first. No blind
auto-retry; no partial batch is published upon request failure. Local
1,700-attempt cap likewise halts safely instead of inventing missing candles.

No workflow self-dispatch token or new permissions introduced. Existing
operator orchestration should check terminal success and the verified
stock cursor, then submit the next bounded run immediately, after a fresh
same-run privacy proof and confirming no other writer. On failure or
unexpected changes stop, reconcile and diagnose before continuation.
Do not pre-queue overlapping runs. Do not auto-enable candidate; obtain
explicit owner merge and first-run approval after exact-head review/CI.

## Proposed measurement

A 600-task baseline at ~20 min corresponds to 30 processed tasks/min. Compare
one candidate run at the same scope and normal market conditions. Record:
elapsed wall time, processed tasks/min, priced/missing tasks and rows, storage
cap/guard outcomes, and any 429s. Verify unchanged pre-existing index and
recovery pins, chain/row integrity and actual cursor after each batch.
Do not claim speed from mock pacing alone: 194,020 extrapolated tasks × 1.05 s
= 56.6h pacing only vs 64.7h at 1.2 s, excluding all overhead and any missing
or additional windows. At a hypothetical 890 tasks/underlying × 218 symbols,
the larger run ceiling may reduce dispatch gaps but the 25-minute budget
still governs. No guaranteed finish date or data completeness.
