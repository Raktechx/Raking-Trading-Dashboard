# Private historical-data downloader — #176

Research data only, not a new scanner, signal, broker integration or strategy.
The requested history is **1 Jan 2019 through the first dispatch's IST date**.
Actual provider entitlements, contract discovery and dates may be shorter.
No missing values are synthesized. Existing public archives are referenced
for coverage, not republished, and new raw data is never written to the
public checkout, public workflow artifacts, cache, stdout, or comments.

## Safe execution order

1. Review the PR and merge it through the ordinary repository approval
   process; GitHub requires a new manual workflow to exist on the default
   branch. The workflow never executes on PRs, schedules or pushes.
2. In Actions, dispatch **Private backtest data (#176)** on main with
   segment **check**. The existing secret named DATA_REPO_TOKEN is confined
   to this job; it GETs the exact private destination's metadata, writes
   only the dedicated README.backtest-data-check.md marker and verifies
   the readback. Check-mode logs say PASS or FAIL with an allowlisted
   diagnostic category and, where relevant, a numeric HTTP status only.
   No response data or credentials appear. A failed check means STOP, no
   market-data requests; do not paste credentials into an issue.
3. Only after the successful marker check, dispatch each segment in order,
   one per run (repeat until complete or complete_with_gaps):

   - stocks_daily: extend the existing stock archive, beginning 2019.
   - index_spot: extend Nifty/Bank Nifty/Sensex 5-minute archive and
     request daily history separately. The documented upstream minute-history
     floor is January 2022; earlier minute windows are recorded unavailable.
   - index_options: provider-discovered expired contracts (daily OHLC/OI).
   - stock_options: provider-discovered expired contracts (daily OHLC/OI).
   - futures: index and stock contract-specific daily OHLC/OI.
   - commodities: gold, silver, natural gas and owner-confirmed crude oil
     futures (main and mini, private data research only). Expired MCX history
     is unavailable via the existing provider; no invented roll series.
     BTC remains excluded. No live strategy or signal change.
   - stocks_5minute: current F&O and existing liquid-equity universe.

4. Each subsequent dispatch first proves the prior marker exists, then
   refreshes and verifies it in that exact run, before accessing provider
   credentials, works within a 25-minute soft budget (35-minute job ceiling),
   and resumes on the next manual run. All segments use at most 600 tasks/run: legacy v1 stocks_daily/index_spot
   atomically buffer existing-format files, and schema2 high-volume segments
   use bundles of up to 25. Verification remains bounded to 100 v1 task
   records per slice. No actual throughput guarantee. No
   automatic dispatch loops. If a provider authentication, entitlement,
   transient access or private-storage failure occurs, stop and report;
   do not mark that missing history complete. A successfully observed
   unsupported interval or empty provider response is documented as a gap.
5. For an independent manifest audit, dispatch the selected segment with
   verify_only=true and verify_offset=0. The job refreshes the private
   README marker in the check step, but receives no market credentials and
   performs no new market writes. It rechecks the saved universe and up to
   100 previously completed task records/shards (v1 offset = task index;
   schema2 offset = batch index), reporting aggregate verified rows and
   next_offset. Repeat at next_offset until null. No market requests.
6. Post the aggregate segment totals, dates, and gaps to #172 (not raw
   market data). Link authorized readers to the private manifest at
   `backtest-data/v1/<segment>/manifest.json`. Only after all segments
   finish, report the combined coverage and any unavailable segments.

## Storage and coverage

The fixed destination is the verified private repository
Raktechx/Raking-Data-Private, branch main. Every read/write rechecks
repository identity and private visibility. API operations are confined to
the dedicated marker and backtest-data namespace. No credentials are logged
or included in a URL. A marker does not bypass fresh privacy checks.
No real orders, Telegram, dashboard or scanner modifications.

- Per-segment manifest: frozen date range, immutable universe path/hash and
  per-symbol plan pointers and counts of fetched/empty/unavailable windows, actual first
  and last dates and rows. Each task's immutable record includes recorded
  contract metadata, source, expiry, lot, strike/side, adjustment and
  universe provenance, bid/ask availability, requested/observed dates,
  gap reasons and a list of hashed gzip shards. CSV columns: timestamp,
  open, high, low, close, volume and OI. Missing OI stays unavailable.
- Shards use deterministic gzip and bounded sizes; exact SHA256, row count
  and dates are verified on readback before a task checkpoint advances.
  No replacement of conflicting previously published market data. A
  partial run can resume without duplicating completed tasks.
- Weekday gaps are candidates, not definitive missing exchange sessions:
  holidays, pre-listing, post-expiry, non-trading/illiquidity and source
  omissions must not be conflated. Intraday intervals are checked within
  observed sessions. Contract identity and current universe do not prove
  historical membership, corporate-action adjustments or liquidity.
- Provider limitations: Upstox historical minute data starts Jan 2022,
  daily from Jan 2000, and expired discovery is Plus-only, documented
  up to six months of expiries, with MCX expiry discovery unavailable.
  For each discoverable contract the complete requested daily range is tried,
  with annual fallback only on explicit provider date-range rejection.
  Minute windows are bounded to 28 days; actual earliest retrieved date is
  recorded, not presumed. Current-day candles may be incomplete until close.
  Tick size is the provider's raw metadata, not independently verified quote units. No paid
  entitlement added. Historical daily candles do not establish executable
  bid/ask, spread, true fill or as-traded corporate-action continuity.

Official documentation:
[historical candles](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/),
[expired expiry discovery](https://upstox.com/developer/api-documentation/get-expiries/),
[expired contracts](https://upstox.com/developer/api-documentation/expired-instruments/),
[API data policy](https://upstox.com/developer/api-documentation/api-usage-policy/).
Only owner-private research use. No public redistribution, no vendor
purchase or sharing access; no presumption of historic contract coverage.


## High-volume completion path (separate follow-up to #179)

Schema2 applies only to index_options, stock_options, futures, commodities
and stocks_5minute, before their first dispatch. The initial two v1 segment
manifests and shard paths are unchanged. No re-download and no merging of
schema1/2 data. The segment manifest's schema and batch_count distinguish
formats; schema2 retains the same aggregate coverage keys for #172.

- Each bundle of up to 25 tasks has one manifest, compressed candles with
  task_id as the first field, per-contract metadata/row counts/first-last
  dates, losslessly compacted candidate weekday gap ranges, and per-shard
  compressed SHA256 and counts. Stable task ids bind the corresponding
  private plan. Every bundle has sequential batch index and previous
  manifest hash. Verify mode checks the chain and exact rows/dates per task.
- A single private nonforced Git transaction publishes bundle files,
  manifest and cursor together: privacy checked before each Git operation,
  stale cursor rejected, immutable file collisions rejected, exact tree
  and blob bytes checked before advancing private main. Failed/rate-limited/
  ambiguous transactions stop; next dispatch reloads private HEAD. No
  external force-rewinds of the destination during capture. Neither raw
  bytes nor private task identifiers are posted to the public repo.
- At 1.2s pacing, 600 tasks consumes at least 12 minutes just for provider
  API calls, excluding discovery/network/verification; actual rate depends
  on provider response latency and GitHub quotas. 25-task bundling removes
  per-contract Git commits/readback churn; the 25-minute budget still
  applies. Inspect actual task counts and monotonic completed windows
  after each dispatch. Thousands of contracts and tens of thousands of
  minute windows can require dozens or hundreds of runs over multiple
  days. We prioritize current F&O equities for 5-minute history, then
  archived liquid universe, without silently reducing scope. No paid
  quota or historical data vendor is authorized. Never assume all
  requested history exists or promise an overnight finish.

Offline request-count fixture (25 synthetic single-row contract windows,
one gzip bundle, no live credentials or data): original v1 per-task
capture + cursor advances issued 600 mocked HTTP operations, including
75 Contents PUTs; schema2 batch publication issued 50 mocked HTTP
operations, including one nonforced ref update. This is a 12x reduction
for this fixture, not a network/real-market throughput claim. Larger
bundles, multi-shard batches, discovery and cursor-only plan checkpoints
have different costs.

## Legacy v1 write optimization (stocks_daily and index_spot)

The first two segments retain schema 1, exact task IDs, frozen plan pointers,
record paths and deterministic CSV.gz bytes. No migration, replacement or
re-download of previously committed records. A v1 buffer stages complete
task/plan updates and publishes all intended immutable objects plus its
latest cursor with the reviewed nonforced Git Data transaction. Flush on
12 newly completed tasks, 24 staged files, 4 MiB, end of segment or bounded
run; the transaction enforces 64 files/8 MiB hard limits. Failed or ambiguous
writes stop, leaving the authoritative last committed cursor for the next
dispatch. Provider pacing, same-run safety proof, privacy checks, prior
segment order and verification code are unchanged. In-flight old runs must
finish before dispatching reviewed new main; do not run multiple writers.

A mixed Contents/Git Data offline fixture with 12 synthetic symbols and 36
windows (24 market requests, 23 rows, 12 existing archive windows, one
empty) measured 1,172 mocked storage HTTP operations/146 commits against
458 operations/4 atomic commits, with identical v1 task-record and shard
bytes. **2.56x fewer mocked storage operations, 36.5x fewer commits** here;
not a real speed guarantee. Provider latency, storage limits, gap discovery
and verification still matter. Existing cursor resume, failure rollback and
ambiguous-commit reconciliation are tested without real data or tokens.

### GitHub API budget and cooldown

A GitHub HTTP 403 by itself is not proof of rate limiting. A 429, or a
403 with an exhausted remaining budget or Retry-After header, now stops
all storage requests in that dispatch with a fixed rate-limit label,
including repository-metadata and marker checks. No raw header values,
response bodies, credentials or market data are printed. An observed
zero core budget on a successful response also prevents the next API call.

For v1 capture only, an observed core quota below 750 stops before a new
atomic transaction or after a verified partial checkpoint; this is a
conservative reserve, not a guarantee against concurrent or secondary
limits. If no quota header is available the existing bounded transaction
and fail-closed privacy behaviour are unchanged. Pending uncommitted work
may be refetched; previously committed data stays immutable. A low-budget
or rate-limit stop is not a segment-completion signal. Respect GitHub's
reset/Retry-After (if unknown allow a conservative one-hour cooldown),
then perform the private safety check and resume the same segment/cursor.
Do not parallelize or blindly retry while limited, weaken any live privacy
check, change account permissions, or switch tokens to evade the limit.


## Temporary, exact-checkpoint stock-options capture while SENSEX is paused

The ordinary order remains unchanged. The independent SENSEX diagnostic #200
returned 69 exact session-open timestamps in 15 of 16 probes, with one empty
response and no saved candles. The overall gate failed, and SENSEX stays
`in_progress`. On 2027-01-01, ordinary capture run 53151461807 advanced the
base checkpoint by 600 rejected/unavailable tasks (459 invalid daily
timestamps and 141 empty responses), adding no valid rows. The audited
base is now 43,369 tasks, 1,743 batches and 796,735 rows; the verified
5,472-row recovery overlay remains unchanged. The frozen gate is explicitly
repinned to this exact audited checkpoint, not weakened.

Only after review and explicit authorization, the manual
`stock_options_while_index_paused` mode may capture the **stock_options**
segment one bounded run at a time while this exact index-options snapshot
remains paused. It uses the existing private-check, same-run marker,
single-writer concurrency lock, normal provider/validation, frozen stock
universe and unchanged stock-options schema2 checkpoint. Both earlier
segments must still be complete or complete_with_gaps. The index-options
base and repair manifest exact Git blob hashes are pinned, checked before
capture and before each batch publication, and rechecked after capture.
Any mismatch halts this mode; it cannot run futures, commodities or
equity five-minute capture, mark index options complete, change the
index-options cursor or apply a timestamp rule/repair. This mode does
not accept verify_only or a nonzero offset. Audit recorded stock-option
batches using the normal stock_options verify_only mode.

The normal stock_options dispatch still requires index options complete;
once index options resumes and the frozen snapshot changes, the temporary
mode becomes unusable. After that segment reaches its normal completion
status, resume stock options through the normal mode from its own
unchanged checkpoint. Report both segments separately on #172 and #176.
Do not claim completion or a profitable strategy from this exception.


## Explicit independent research segments

To avoid waiting for every stock/index option contract before collecting data
needed for research, the owner may explicitly dispatch `futures_research_independent`,
`commodities_research_independent`, or `stocks_5minute_research_independent`.
These are one-target-per-run modes. During stock-first acquisition, the
independent futures mode stops before the first index identity in the
frozen stock-first universe, leaving its manifest in progress; normal
ordered futures capture can later resume at that cursor. They require completed (or completed with
gaps) equity-daily and index-spot prerequisites, valid existing index and stock
options checkpoints, and the unchanged verified index recovery overlay. Other
later research manifests may be absent, in progress, or terminal. Every
non-target manifest (including absence) is frozen for the run and checked
before each atomic batch publish and at return; drift fails closed. Ordinary
segment dispatch retains its normal ordering gate. Verification uses the
ordinary segment's verify-only mode. No non-target checkpoint is written or
declared complete, and no market provider, time/row cap, timestamp/price
admission, credential, single-writer group, private-storage or same-run
guard is changed. Commodities remain research only. These modes do not imply
a complete data set or profitable strategy.
