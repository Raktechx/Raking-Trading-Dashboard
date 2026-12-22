# Research run registry

The live scan and manual backtest/research workflows write schema-versioned JSONL
manifests and archive them as uniquely named GitHub Actions artifacts. Every artifact
has explicit **90-day retention** and a SHA-256 sidecar. Run ID plus attempt forms
the immutable identity; reruns never overwrite earlier attempts.

Each record contains study name, run ID/attempt, full code SHA, deterministic hash
of `raking/config.py` and `STRATEGY.md`, source, UTC timestamps/date range,
coverage-count status, and variants extracted from the generated report where the
report exposes them. The stockfinal report's real-price row and missing-candle
counts are retained as report-level counts only: its expected eligible contract-bar
denominator is not available, so the denominator remains null. Other reports that
do not expose counts are marked not reported; null is never treated as zero.

Before a research artifact expires, promote every material result to a versioned
repository research report and retain a compact manifest entry containing the run
ID/attempt, code SHA, rules/config hash, artifact checksum, data range/source,
coverage denominators and missingness categories, and variants tried. Never put
tokens, credentials, account identifiers, or other private data in a registry
record. The registry is metadata for paper/research reproducibility only; it does
not authorize live strategy or order changes.
