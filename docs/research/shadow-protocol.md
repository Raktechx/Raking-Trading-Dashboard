# Prospective shadow-variant protocol (WP-C7)

The offline shadow journal is a preregistration and observation mechanism, not a new production strategy or an alert producer. No variant has been executed or promoted by this work. The source artifact(s), frozen spec, and dated cost evidence must be independently retained and verified against their stored SHA-256 hashes; a caller-provided digest is provenance, not cryptographic proof of an exchange session. Use a separate file under a research working directory, never the live store.

## Frozen studies (specification only)

| Family | Proposed comparison (freeze before observation) | Required evidence |
|---|---|---|
| Opening range | Existing range logic vs candidate opening-range widths/windows in an offline variant | Timestamped index futures candles, complete window and elapsed time, matching option prices |
| VWAP/EMA | Existing trend filter vs predefined VWAP/EMA combinations | Time-aligned spot/future volume and indicator inputs, no future bars |
| Expiry day | Existing rules vs an explicitly identified expiry-day subgroup | Dated contract calendars/lots, exchange session, exact option series |
| ATM strike | Existing ATM selection vs predefined neighboring strike comparison, buys only | Signal-time spot, listed strikes, expiry, entry/exit premiums and liquidity |
| Swing | Existing frozen RSI2 strong baseline vs separate trend/liquidity or holding/exit variant | Point-in-time universe, dated equities/volume, entry/exit and costs; no additional alert |

Use the master order's offline train/test windows (16 Nov–10 Dec and 11 Dec onward) separately; historical replay is **not** a prospective shadow period. Freeze and hash the exact versioned variant definition and data/source assumptions before the first observed session. Record each genuinely observed closed paper trade with exit observation timestamp, source-artifact hash, and costs evidence; leave unknown net values null rather than zero. Provide all three 0/0.5/1% slippage net estimates, from documented dated honest costs. The recorder accepts no retrospective observations, future observations, or weekend days. Record an independently retained same-day session-close report for every genuinely observed session, including zero-trade sessions; never manufacture these reports.

The journal locks append operations and verifies a checksum per line. An incomplete or corrupt record blocks further writes; retain the original evidence and resolve under review. A crash may leave a lock directory; inspect and remove it only when no writer is active. Never delete or overwrite conflicting history.

The review guard requires at least 10 distinct observed sessions, 20 closed observations, session-report coverage, complete net amounts and cost provenance, and a positive deterministic day-block 95% lower bound for mean net rupees per observed session in **all** slippage cases. This small-sample screen does not establish an edge; Muse independently verifies source artifacts and recomputes metrics, and Claude must approve any later change. There is no automatic promotion API. No live scanner, dashboard, Telegram, broker API, or strategy file calls this module.

## Starting a real prospective run after approval

No live or scheduled process has been enabled. The first prospective run
must wait until the code is merged, a specific variant definition is frozen
and approved for alert-free research, and a genuinely observed local source
can be supplied. Source artifacts must be retained privately for the review;
never include broker credentials or unpublished private identifiers. On the
day before, or before 09:15 IST on the first eligible trading day, write the
versioned spec to a local research file and register its SHA-256:

```bash
python -c 'from pathlib import Path; from hashlib import sha256; from raking.shadow import register_variant; spec=Path("study/spec.json"); print(register_variant(Path("study/shadow.jsonl"), variant="or-study", family="opening_range", spec_sha256=sha256(spec.read_bytes()).hexdigest()))'
```

During each subsequent actual session, the independently frozen offline
study must capture timestamped observations and retain its original source
and dated cost-evidence artifacts. After the normal session close, provide
a local JSON report using exactly these fields:

- `schema_version`: integer 1.
- `shadow_variant` and `shadow_spec_sha256`: exact preregistered name and
  spec digest; `shadow_session`: the actual current IST date.
- `shadow_report_observed_at`: timezone-aware timestamp of the observed
  report, not later than receipt. A complete session report must be observed
  at or after 15:30 IST.
- `shadow_expected_closed`: integer number of closed observations expected
  by the retained report; it must be at least the supplied observed count.
- `shadow_observations`: array, with exact keys per observed closed trade:
  `shadow_trade_id` (stable SHA-256), `shadow_observed_at` (timezone-aware
  observation timestamp), `shadow_source` (`observed_market_bars` or
  `observed_quote`), `shadow_source_sha256` (retained original source
  evidence), `shadow_net_pnl` (object with exactly `"0"`, `"0.5"`, `"1"`
  keys, numeric only if honest dated cost evidence exists, otherwise null),
  `shadow_cost_evidence_sha256` (retained cost-evidence digest or null).

No other input fields are accepted. This runner neither fetches data nor
evaluates proposals on its own, and cannot establish source authenticity;
do not manufacture reports for holidays, missing data, or prior dates.
Compare actual exchange/session evidence before calling it. Run, on the
same IST day as the report:

```bash
python -m raking.shadow_runner study/shadow.jsonl or-study --source study/today-observed.json
```

If the source was genuinely unavailable, record that fact instead:

```bash
python -m raking.shadow_runner study/shadow.jsonl or-study
```

This writes an explicit unobserved coverage record with unknown expected
count, not a fabricated zero-trade session. A partial report logs its
missing count but does not count toward the session guard. A complete
zero-trade report counts only if backed by actual source evidence. The
runner fails closed on incorrect variant/spec, future or stale dates,
duplicate trade identities, malformed payloads and mismatched evidence.
No automatic schedule is included because a valid same-day evidence
producer is not yet available; do not add automation that substitutes an
empty report when data is missing. After enough real observations, inspect
`review_readiness(Path("study/shadow.jsonl"), "or-study")` in Python, then
submit actual evidence/coverage and output for Muse/Claude review.
