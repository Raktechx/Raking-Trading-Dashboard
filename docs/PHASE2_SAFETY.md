# Phase 2 safety and quality (P2-K)

The new read-only CI workflow runs on source pull requests and manual review.
It never deploys, dispatches other workflows, writes main or uses repository
secrets. The existing scanner and production workflows are unchanged.

## Local review

```sh
python -m pip install -r requirements.txt pip-audit==2.9.0
python -m tools.phase2_safety --base <exact-base-sha> --output /tmp/safety-offline.json
python -m pytest -q tests/test_phase2_safety.py tests/test_phase2_economics_properties.py
```

Omit `--base` to inspect all tracked text. A precise base selects committed
changes to ordinary text source/document/data/config paths; no Git fetch is
performed. Binary archives and unknown extensions are not scanned; unreadable,
oversize (16 MiB), or unsafe selected text causes a finding. This is a bounded
common-pattern scanner, not a complete scan of repository history. It detects
private-key headers, common GitHub/cloud/API token prefixes, Telegram bot token
shapes, JWT-like literals and high-confidence quoted credential assignments.
Findings contain **path, line and category only**, never matched content or
raw exception details. No blanket exemption for tests. Source-pattern findings
fail the workflow. Actual credential rotation remains an owner's action.

The workflow audit parses YAML and verifies explicit workflow grant envelopes,
job escalation, write grants or secret expressions on PR jobs, and
pull_request_target. The existing privileged production capabilities
(legacy scanner, research/backup, Pages, watchdog) remain unchanged per owner
scope; no claim is made that a declared envelope proves least privilege in
every runtime circumstance. A new workflow receives at most contents-read
unless independently approved and the explicit reviewed envelope is updated.

## Offline dependency report (no unsubstantiated clean bill of health)

Normal package installation is the only package network step. The check itself
enumerates installed distribution names/versions and runs pip check (consistency
only). Where pip-audit is installed, it collects a **dry run** with
`--local --dry-run`, empty HTTP cache, no-index environment and a Python
socket blocker. It does **not query an advisory service**. The pip-audit
dry-run's generic stdout is deliberately discarded because it is not a
vulnerability verdict. Advisory count is null and status
`not_audited_no_offline_advisory_report` when no dated local report is provided.
This cannot prove absence of vulnerabilities.

An independently obtained pip-audit JSON result can be compared against this
exact environment, completely offline:

```sh
python -m tools.phase2_safety --output /tmp/safety-offline.json \
  --audit-report /local/approved/pip-audit.json --advisory-as-of YYYY-MM-DD
```

The supplied artifact is bounded and SHA-256 recorded; the given advisory date,
exact version matches, skipped/missing packages and advisory counts are
reported. No descriptions, URLs, credentials or unrelated packages are printed.
The artifact and advisory date are not independently authenticated by this
command. A reconciled vulnerability match fails the command. No automatic
upgrades, unfrozen dependency replacement or claims of a security clearance.

## Safety report fields

* `secret_pattern_findings[]`, `workflow_findings[]`: path, line (or null),
  category fixed by the checker. No source values.
* `dependencies.installed[]`: normalized Python distribution name and installed
  version only. installed_count integer. dependency_consistency pass/fail.
  pip_audit_dry_run tool_unavailable/completed_no_advisory_query/dry_run_failed.
* vulnerability_audit status; advisory count null when no approved supplied
  report, otherwise count, advisory_as_of ISO date, report_sha256, matching
  audited, skipped/version mismatch, missing, vulnerable distribution counts,
  source_authentication not_verified. limitation is fixed explanatory text.

## Arithmetic regression

Seeded property tests exercise 150 date/symbol/cost combinations and 150
hypothetical size/fee/risk combinations, including exact floor, next-lot
budget violation, quantity, monotonic capital and break-even. Independent
Decimal-worked numerical long call/put payoff goldens verify strike loss,
attainable break-even, both directional profit endpoints and standalone SVG.
All paper and offline only; no position sizes or strategy decisions are
applied to the trading engine.
