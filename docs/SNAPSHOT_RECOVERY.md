# Dashboard snapshot recovery

The live-scan job is the only writer of `docs/snapshot.json`. Streamlit,
GitHub Pages and the swing workflow must never publish or repair this file.

## Failure meaning

A failed `raking.snapshot_source` step emits a GitHub Actions error and leaves
the previously committed snapshot untouched. In particular, a corrupt or
invalid existing snapshot is not silently replaced. A missing current snapshot
is different: the first valid publication starts at sequence 1 only when no
previous-good pointer exists. If the previous-good file exists, a missing
current pointer requires an explicit recovery decision to avoid sequence reuse.

Before replacing a valid current snapshot, the publisher atomically writes the
validated prior current projection to `data/snapshots/previous-good.json` under
the same store lock. This is a public-field-only backup, not raw ledger data.
The first publication has no predecessor. A failed backup write prevents a
current write; a failed current write can leave both pointers at the same prior
snapshot. Corrupt pointers are preserved, and conflicting order/sequences or
backward timestamps are rejected. Previous-good is not a dated archive and is
not pruned by the 60-day archive retention rule. The close archive/prune step
after a successful current write is a separate operation; an error there does
not roll back an already published current pointer.

The staging helper `raking.dashboard_data.load_staging_snapshot` accepts an
explicit previous-good path and validates both inputs. When it uses the backup,
it always returns status `stale`, reason `previous_good_fallback`, the current
failure reason as `fallback_reason`, and unaltered source identity and timestamp.
The staging renderer must visibly expose these labels and not describe stored
feed statuses as live. Missing, invalid or future-dated backups are rejected.
The legacy dashboard loader remains unchanged in fallback behavior. The
existing snapshot contract checksum algorithms are preserved (schema migration
is separate; v1.1 excludes `generated_at` from content hash); a backup does not
provide independent source authentication.

The snapshot health fields are derived only from `data/live_state.json`.
Missing, malformed, future-dated or older-than-15-minute scan metadata is
reported as unavailable/stale, never healthy. The producer currently records
one common `checked_at` timestamp for the index and stock scan statuses; the
snapshot repeats that actual scan timestamp for each status-bearing feed and
does not claim independent per-feed source timestamps.

## Close-snapshot push failure check

The close publisher must not mark the day complete until the close snapshot
commit has been pushed successfully. If snapshot generation, pull/rebase, or
push fails, the workflow emits a warning, leaves the day guard pending, and
retries on the next outer-loop pass. The live scan loop is not exited or
short-circuited by this close-publication failure. If the close publication
still has not succeeded when the runner ends, the workflow reports an Actions
error and exits non-zero.

To verify this behaviour in a non-production test run, make the close
publication's git push fail (for example, by using a test branch with
contents-write permission unavailable) and confirm all of the following:
- The run log contains the close-snapshot warning.
- The close day guard remains unset after the failed attempt.
- The workflow continues its outer loop rather than exiting the scan step.
- A subsequent successful publication sets the day guard; if every attempt
  fails, the scan step ends with the snapshot-publication error and exit code 1.

Do not disable repository write permissions or deliberately break the live
workflow to perform this check on the production branch.

## Recovery procedure

1. Open the failed live-scan run and read the exact exception emitted by the
   snapshot publisher. Do not dismiss the Actions error or treat the old page
   as current.
2. Inspect `docs/snapshot.json` and the latest dated file in
   `data/snapshots/` read-only. Preserve the invalid file for diagnosis.
3. Compare the current file with the strict schema and content hash using
   `raking.snapshot.validate_snapshot`. Do not hand-edit its hash or copy an
   arbitrary older snapshot over the current pointer.
4. If the current snapshot is corrupt, have the project lead review the
   evidence and explicitly authorize the repair source/procedure. The existing
   dashboard stays unavailable until a valid publication is restored. Staging
   may show an independently validated previous-good copy only as stale, with
   its original timestamp and explicit fallback reason.
5. After the authorized repair, dispatch the live-scan workflow and verify
   that publication succeeds, the snapshot ID sequence is valid, the hash
   validates, and the new commit is visible. Record the recovery in the issue.

Never add a second writer, bypass `store.locked()`, suppress the failure, or
make the renderers write/repair snapshot data.
