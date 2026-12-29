# Stock-options priority discovery (research planning only)

The owner wants the quickest usable priority cohort **and** eventual full coverage.
The live stock-options manifest is currently sequential, with a content-addressed
universe, frozen per-symbol plans, prefix cursor and chained batches. Reordering
an active plan or universe would change what a cursor denotes and can lose tasks.
This PR deliberately **does not change capture or its order**, permissions,
workflow, source normalization, API rate, strategy, or data. It adds an offline
classifier and audited manifest-count report, the prerequisite to a safe reviewed
priority scheduling mechanism. The existing download continues uninterrupted.

## Run (private local environment only)

Export/read a single pinned private-repository commit's manifest, universe,
committed plan pages and batch manifests into a private local snapshot preserving
paths. Do not publish raw files. Do not select orphan discovery generations.
Provide verified SHA256 hashes of exact manifest and reference archive bytes
(e.g. computed on the pinned local files). The daily reference archive format
is `sym,date,close,volume`, as in `data/swingbars_research.csv.gz`. Verify its
source/adjustment provenance separately; this utility verifies bytes, not market
data accuracy. Use a fixed anchor date at or before the manifest's frozen end.
For example:

```shell
python -m raking.backtest_priority_report \
  --snapshot /private/snapshot --manifest-sha256 <sha256> \
  --archive /private/archive.csv.gz --archive-sha256 <sha256> \
  --anchor YYYY-MM-DD
```

Output is only aggregate cells (liquidity tier × strike bucket × expiry era ×
priority candidate × processed state), task counts, dates and known/unknown
coverage labels. No symbols, task IDs, credentials, prices or row contents.
Manifest and archive hashes are checked before and after reading; use a single
immutable checkout, not a moving live copy. Full ordered task identity,
universe hash, plan/page count, cursor, ordered batch membership, prior hash
chain and aggregate counts reconcile. This is a **manifest-only** audit: it
does not verify compressed candle shards; the existing private audit remains
required separately before research. Failures output only a fixed message.

## Fixed planning heuristic (not a trading rule)

* Rank only the frozen F&O universe, by median daily close × volume over the last
  20 observed sessions strictly before the anchor, within 45 calendar days and
  with latest observation within 7 days; tie-break symbol lexicographically.
  Missing/inadequate coverage is `liquidity_unknown`, not ranked zero.
  Top 50 is among *rankable* underlyings, not claimed top 50 of all 218 if any
  liquidity is unknown. This is a current-universe prioritization, not historical
  membership or factor evidence.
* For each discovered expiry, use latest available underlying close strictly
  before min(anchor, expiry), at most seven days old. Nearest discovered strike
  to that reference (lower strike on ties) and ±2 distinct observed strike
  levels on each side, both option types; no invented strike increment.
  Missing prices produce `reference_unknown`. This is **a retrospective capture
  planning label only**; the close near expiry could be in the future relative
  to historical entry signals. Never use this strike label as a backtest filter,
  ATM at trade entry, or claim actual contract availability at the reference.
* P1 candidates = top-50 rankable symbols × near-grid × recent expiry (within
  trailing 365 days) or listed/future expiry. P2/unclassified contains everything
  else, including every unavailable/discovery/error task; nothing is discarded.
  Candidate set is provisional until all relevant plan and reference coverage
  is available. No P1-ready flag is asserted by this tool. The owner may review
  the exact counts and choose a separately gated capture plan. Keep original IDs
  and report the complete discovered denominator regardless of priority.

As of this development, first frozen plan observed 890 tasks across 9 pages
(773 expired ready, 116 listed ready, 1 discovery gap), and the universe is 218.
The rest have not yet been discovered; **exact total/priority denominators
unknown**, so no guaranteed ETA or extrapolated strike count. The current
capture's pointer and plan must not be changed.

## Follow-up scheduling (not implemented or authorized by this PR)

1. Keep capture at the existing safe boundary; fully preserve and audit all
   committed batches. Freeze a dated universe/ranking specification and
   independently verify the reference data and plan inventory. Discover
   additional underlyings serially using the existing provider pacing and
   entitlement, only with a reviewed workflow change and one writer.
2. In a separate immutable discovery/scheduling namespace, freeze plan
   generations and stable(full task) identifiers. Link each scheduled task
   to its immutable original plan position. Never edit the original plan,
   cursor or existing data. Preserve an explicit disposition for each original
   task, including all unavailable/unknown cases.
3. Build an append-only priority schedule over discovered unprocessed tasks.
   Reconcile prior committed IDs first; prove schedule is a bijection
   partition (committed prefix plus P1, P2, unresolved), no silent omission,
   duplicate processing or prioritizing known results. Persist schedule hash
   and cursor atomically; enforce same-run private check and one writer.
   Discovery incomplete: no full-segment completion claim.
4. Before starting priority cohort research, require all its expected plans,
   denominator, honest gap report and shard integrity verified (and valid dated
   prices, executable fills, costs, holdout, independent review). Distinguish
   captured data from research-ready evidence. Results remain research only,
   not profitable-strategy assertions or live changes. Full archive follows.

Only this read-only classifier is included now; no new provider calls, capture
or external publication.
