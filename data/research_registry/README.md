# Research run registry

The live scan workflow writes one schema-versioned JSONL record per GitHub Actions
run and uploads it as an immutable artifact named with the workflow run ID and
attempt. Artifacts have an explicit **90-day retention**; reruns have a distinct
attempt identity and are never overwritten.

Each record contains the workflow run ID/attempt, full code SHA, a deterministic
hash of `raking/config.py` and `STRATEGY.md`, source, UTC timestamps/date range,
coverage-count status, and the variants tried. The live scanner does not currently
calculate the option-candle expected-row denominator, so its coverage counts are
explicitly null and marked `not_collected_by_live_scan`; they must not be read as
zero coverage or as an audited option-data coverage result.

Before a research artifact expires, promote every material result to a versioned
repository research report and retain a compact manifest entry containing the run
ID/attempt, code SHA, rules/config hash, artifact checksum, data range/source,
coverage denominators and missingness categories, and variants tried. Never put
tokens, credentials, account identifiers, or other private data in a registry
record. The registry is metadata for paper/research reproducibility only; it does
not authorize live strategy or order changes.
