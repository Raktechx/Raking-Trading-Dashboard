# Operations runbook

**Scope:** paper signals, alerts and public dashboard only. Never place a real
order, change a trading rule, expand the session, or regenerate a signal to
repair an outage. Handle incident diagnostics read-only first. The owner or
Claude (project lead) controls production restart/recovery, secrets and the
final merge. ChatGPT may open a minimal `EMERGENCY` fix PR for a live scan
failure but does not operate production or merge/push main.

## 1. Identify the incident

Record incident time in IST and UTC, affected surface, observed message, exact
commit or run ID, last known good source time, affected data sources, and whether
NSE/BSE is expected to be open. Do not paste raw exception bodies, credentials,
private account information or screenshots containing them.

| Surface | Expected source | First check |
|---|---|---|
| Original Streamlit: [live app](https://raking-the-trader.streamlit.app/) | `app.py`, original data loaders | Wake if sleeping; compare actual displayed data time with original page and current scan commit |
| Original Pages: [live page](https://raktechx.github.io/Raking-Trading-Dashboard/) | `raking/site.py`, `docs/index.html`, approved production publishing route | Check published revision, then `docs/snapshot.json` |
| Next HTML: `docs/next/index.html` | Matching `docs/next/staging_snapshot.json` | Check checksum, source time, stage build and browser CI; do not publish to original route |
| Next Streamlit: `pages/next.py` | Same validated stage snapshot and allowlisted research files | Compare seven sections and metrics with exact stage HTML and source contract |

Check [Actions](https://github.com/Raktechx/Raking-Trading-Dashboard/actions)
and current main revision. Original stays protected until a separate
**SWITCH LIVE DASHBOARD** PR after independent Muse verification and Claude
approval. A healthy stage does not prove live is healthy, and an unavailable
stage does not justify replacing the live page.

### Read-only command examples

Use a clean temporary clone, trusted configured origin, and a pinned SHA.
These are examples for an authorized operator with Git/GitHub CLI already
authenticated; never print credentials or use a privileged token for diagnostics.

```sh
git clone https://github.com/Raktechx/Raking-Trading-Dashboard.git incident-review
cd incident-review
git fetch origin main
test -z "$(git status --porcelain)" || exit 1
REV="$(git rev-parse origin/main)"
git checkout --detach "$REV"
test "$(git rev-parse HEAD)" = "$REV" || exit 1
printf 'Inspected revision: %s\n' "$REV"
gh run list --repo Raktechx/Raking-Trading-Dashboard --workflow scan.yml --branch main --limit 10
gh run list --repo Raktechx/Raking-Trading-Dashboard --workflow watchdog.yml --branch main --limit 10
gh run list --repo Raktechx/Raking-Trading-Dashboard --workflow dashboard-pages.yml --branch main --limit 5
gh run list --repo Raktechx/Raking-Trading-Dashboard --workflow wake.yml --branch main --limit 5
python - <<'PY'
from pathlib import Path
import json
from raking.snapshot import validate_snapshot
from raking.staging_snapshot import read_staging_snapshot
validate_snapshot(json.loads(Path("docs/snapshot.json").read_text()))
print("Original snapshot validates")
for path in [Path("docs/next/staging_snapshot.json")]:
    if path.exists():
        read_staging_snapshot(path)
        print("Staging snapshot validates")
PY
```

Install only repository-pinned/approved dependencies in an isolated environment
as needed. A successful validation checks contract/integrity, not market
freshness or authenticity. If either file fails validation, inspect the failure
without sharing raw payloads. For the stage, run `python -m raking.next_release
--output-dir docs/next` inside the isolated, pinned temporary clone, compare
canonical metrics, and record both build and source observation timestamps.
Do not commit incident-generated artifacts.

## 2. Diagnose freshness and workflow health

1. Is the exchange expected to be in its normal permitted session
   (09:15–15:30 IST, weekdays), accounting for known NSE/BSE closures and
   shortened/delayed sessions? Outside the session (including holidays), a
   stored close or stale observation is expected; no new signal is not an
   outage. Calendar unknown is not proof of either an open or closed exchange.
   Do not broaden hours or infer a closure from missing data.
2. Inspect `data/health.json` as documented in [HEALTH.md](HEALTH.md):
   last scan, cycle start/finish, source status, last recorded/good checks,
   stale fallback, component outcomes and error counts. Compare timestamps
   with actual IST session and source coverage. A successful subprocess does
   not prove every feed is fresh. Failures in one source need not stop others.
   A missing or future timestamp is unknown, not healthy.
3. Inspect WP-G2 `data/staging_operations.json` and the staging System
   page's operational status. During a known expected session, no update for
   **more than 10 minutes** is the stall threshold; the recorded flag depends
   on when the monitor actually executes. This is visibility only, not a
   promise of instant detection or a new trading decision. Check monitor
   timestamp and workflow status independently; missing/old monitor data is
   unavailable, not an all-clear. The separate existing legacy watchdog
   checks restart windows (15–30 minutes and reminder 60–75 minutes) and can
   dispatch a scan and send Telegram notifications; do not confuse them
   with the new diagnostic flag or run it merely for inspection.
4. Check scan workflow status (queued/in progress, cancelled, failed,
   succeeded) and last commit with actual data. It runs long, checks market
   timing, and self-chains. Existing non-cancelling scanner concurrency can
   cause a queued duplicate; inspect active and queued runs before considering
   restart. A stale snapshot with recent healthy scan means investigate
   generation, rebase/push and deployment separately. A fresh static build
   does not upgrade source freshness; stage's actual snapshot observation
   age is independent (15-minute validity window).
5. For an asleep Streamlit host, use its normal wake button or review the
   Wake dashboard run. Wake is not a scan or data refresh. Check the
   currently approved Pages deployment source; the paired Pages workflow's
   automatic schedule was disabled when the original was restored. Do not
   dispatch it on main just to diagnose because it can publish a different
   page. Compare the deployed revision to the intended original source.
6. If provider status indicates source outage, missing candles, validation
   failure, authentication/permission failure or stale fallback, record the
   category and time. Use [DATA_RELIABILITY.md](DATA_RELIABILITY.md). Do
   not weaken validators, retry indefinitely, substitute another contract,
   insert fills, or present unavailable data as zero.

### Restart or repair (owner/Claude)

Only if confirmed stalled after checking the existing watchdog, scan run,
session, source and concurrency: owner/Claude may resolve the failed or
conflicting active run and dispatch **one** existing main workflow from Actions
→ Raking the Trader - live scan → Run workflow, branch main. This is a production
operation; it can update paper records and send normal Telegram alerts. Avoid
repeat dispatches; watch the new run and its next actual cycle. If the run is
already healthy or queued behind a functioning scan, wait for its handover
instead. No builder dispatches or cancellations.

If the snapshot is corrupt or close publishing fails, follow
[SNAPSHOT_RECOVERY.md](SNAPSHOT_RECOVERY.md). The existing scanner is the only
original snapshot writer. Preserve the broken file for diagnosis; inspect and
validate the public `data/snapshots/previous-good.json` and dated snapshots
without overwriting current. Original and staging backups are different
contracts. A validated prior stage copy may be displayed only with explicit stale
fallback, preserved timestamp and reason; never label it current. The lead
authorizes repair and verifies monotonically valid publication and the pushed
close snapshot. No renderer writes data or resets deduplication state.

## 3. Production rollback in one reviewed PR

Before the future switch, Claude records the reviewed original production
commit SHA, switch merge SHA and deployment configuration (source branch/path,
Streamlit entrypoint, approved Pages route). The SWITCH PR must isolate
presentation/routing so reverting it restores the original, not the scanner,
paper records or research history. Keep the original code available; do not
delete it on switch.

If switch causes a production regression, first stop further deployment
changes, preserve exact evidence, and compare switch diff to the latest main.

Authorized builder prepares only a rollback PR from current main:

```sh
git fetch origin main
test -z "$(git status --porcelain)" || exit 1
BASE="$(git rev-parse origin/main)"
git switch -c ai/chatgpt/rollback-live-dashboard "$BASE"
test "$(git rev-parse HEAD)" = "$BASE" || exit 1
# Set PRE_SWITCH and SWITCH to the independently confirmed full SHAs from the
# switch record. Inspect the diff; never guess or substitute an older data SHA.
git merge-base --is-ancestor "$PRE_SWITCH" "$SWITCH" || exit 1
git merge-base --is-ancestor "$SWITCH" "$BASE" || exit 1
git diff --name-status "$PRE_SWITCH" "$SWITCH"
# Restore only the exact presentation/routing files altered by SWITCH. Example
# if those three files were its entire presentation diff:
git restore --source="$PRE_SWITCH" -- app.py raking/site.py docs/index.html
git diff --check
git diff --name-status
python -m pytest -q
python -m pyflakes raking tests app.py
```

That restore command is an example, not a blind complete rollback: Claude
verifies every actual routing file (including deployment workflow if switched)
against the recorded switch diff and ensures legitimate subsequent fixes are
retained. Rebuild the original generated HTML using current validated sources
via the approved original publishing procedure; never deploy stale historical
data just because presentation came from the prior commit. If the switch was
an isolated merge, reverting that single PR is another valid approach, subject
to the same checks. No raw data, scan state, secrets, strategy files or unrelated
commits belong in the rollback diff. No reset, force-push, branch-protection
change, or direct push to main.

Open the single rollback PR with the source/switch SHAs, diff review, outage
evidence, tests, and staging verification. Claude/owner reviews and merges,
then verifies the original Streamlit and Pages routes, published commit and
source timestamp; inspect the next actual scan/close. If hosting settings outside
the repo were changed, owner restores their recorded original values in the
host UI; the SWITCH plan must avoid such non-revertible routing where possible.
Reverting WP-F before switch needs no production rollback.

## 4. Secrets and permissions

The owner alone replaces credentials in the service/provider and GitHub UI:
Settings → Secrets and variables → Actions. Rotate the affected
`UPSTOX_ANALYTICS_TOKEN` / `UPSTOX_ACCESS_TOKEN` or Telegram bot token/chat
identifier (as applicable). Never paste values in an issue, commit, PR, log,
terminal command history or chat. Do not request them from the owner or add AI
API keys. Revoke the compromised/expired credential through its provider
and update its existing GitHub secret; keep permissions narrowly scoped.
If a running job still has old environment values, owner/Claude coordinates
its safe next run. Do not expose an old value while verifying.

Owner may run existing `test.yml` ("Test connection (Telegram + Upstox)")
from the reviewed main branch. **It sends an actual Telegram test message**
and fetches provider data; it is not a dry test or a real trade. Verify its
success/status and subsequent actual scan/source timestamps, without sharing
response bodies, tokens or private identifiers. No automatic credential
rotation or builder invocation. If compromise is suspected, follow provider
revocation guidance and retain only redacted incident evidence.

Workflow principles (see [WORKFLOW_AUDIT.md](WORKFLOW_AUDIT.md)): review
explicit least permissions per job; read-only
checkout and disabled credential persistence for tests/staging; write access
only for approved bot writer, dispatch and deployment duties. Keep distinct
concurrency groups, bounded timeouts and no secret echo, environment dumps,
untrusted PR code with secrets, or arbitrary request bodies in logs. Existing
scanner serializes writes; do not bypass its lock or add another original
snapshot writer. Stage and weekly backup must not run as production scans.

## 5. Weekly ledger backups and audit recovery

WP-G4's `master-ledger-backup.yml` workflow (Saturday 10:00 IST) uses
the separate `paper-ledger-backups` branch for weekly, derived public
allowlisted paper ledger backups, independent of the original live snapshot.
It must use its designated branch and `.paper-ledger-backups` sentinel,
date-stamped `ledger-YYYY-MM-DD.json` files and validated schema/checksum; it
must refuse unexpected branch contents instead of replacing history. This is
not a mirror of all of `data/`: raw stores, broker identifiers, tokens, caches,
private logs, environment configuration, and raw workbook files are excluded.
Check the weekly workflow and backup commit/checksum, captured source revision,
record counts, reconciliation and capture timestamp. A skipped or missing
backup is a gap, not proof of zero records. Do not make the first backup by
hand on main, force-push, or delete history.

For a restore audit, fetch the selected immutable backup revision into an
isolated checkout, verify its sentinel, schema, checksum (using the reviewed
main version of `python -m raking.ledger_backup --verify PATH`) and provenance
against the captured source revision and compare counts and public ledger
totals (recorded options modeled net distinct from blocked counterfactuals;
equity net excludes unverified costs). Record the results and gaps, and
reconstruct only a read-only audit view if needed. Never replay the derived
backup into raw `data/signals.json`, `data/pullback_signals.json`, scanner state,
alert history or the original snapshot: that could duplicate alerts, corrupt
open records or erase subsequent sessions. Lead-authorized raw-store recovery
would be a separately reviewed incident-specific plan.

## 6. Closure and acceptance evidence

Close an incident only when the owner/lead has confirmed the intended route,
validated data and public freshness labels, and the actual scan/close status.
Log the root cause, affected sessions, fix/rollback PR, and verified evidence
with timestamps and commit/run IDs. Do not claim verified net where fees or
observations are missing, or create simulated historical days.

The final stability gate is **five actual trading days after the approved
SWITCH**. Maintain one row per genuinely observed exchange trading session,
not five calendar days and not a count of green tests. For each row record:

- Market date IST, known session windows/closures, expected vs observed scan
  cadence and longest gap, relevant scan/close/watchdog/monitor run IDs.
- Last successful and failed source checks, fallback/stall incidents, recovery
  duration and explanation, snapshot sequence and freshness; a quiet signal
  day still requires genuine healthy data.
- Both original approved route and its replacement status as applicable,
  matching public view numbers, snapshot reconciliation, modeled cost
  coverage and any unavailable data; CI and phone-width browser evidence.
- An independent verifier's status and evidence links, and any open defect.

A known exchange holiday is not a success day; missing telemetry, unexplained
gaps, corrupt snapshot or unresolved regression prevents declaring stability.
Where a partial exchange session is genuinely open, record the expected
shortened window and actual evidence. After repair, start a fresh five-trading-
session observation window for the corrected deployed revision if a material
failure interrupts stability. Include no hypothetical or backfilled successes.
Muse independently reruns tests, recomputes research, checks mobile behavior and
posts Verified/Defect; Claude approves the switch and reviews the actual
post-switch evidence. Neither build completion nor a staged screenshot proves
production stability.

## Phase 2 stage operations (not live)

`python -m raking.next_release` builds three staged files from the same capture: HTML, `staging_snapshot.json`, and checksum-linked `phase2_snapshot.json`. If the pair is missing/mismatched, Streamlit displays existing staging views without Phase 2; never substitute raw/live records. The generated HTML contains a bounded inline public model (lossless compression on larger captures) and hash-pinned inline script CSP. PWA cache is scoped to `/next/`, not the live root; it may contain stale public observations, which remain explicitly labeled. Private local journal/watchlist/calculator settings are not transmitted or included in stage artifacts. Test with the two browser check tools; the actual production switch and rollback remain a separate reviewed presentation-only PR. Do not use this stage to place any orders or change production scan configuration.
