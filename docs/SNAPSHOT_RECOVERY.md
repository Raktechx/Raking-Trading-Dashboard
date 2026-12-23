# Dashboard snapshot recovery

The live-scan job is the only writer of `docs/snapshot.json`. Streamlit,
GitHub Pages and the swing workflow must never publish or repair this file.

## Failure meaning

A failed `raking.snapshot_source` step emits a GitHub Actions error and leaves
the previously committed snapshot untouched. In particular, a corrupt or
invalid existing snapshot is not silently replaced. A missing current snapshot
is different: the first valid publication starts at sequence 1.

The snapshot health fields are derived only from `data/live_state.json`.
Missing, malformed, future-dated or older-than-15-minute scan metadata is
reported as unavailable/stale, never healthy. The producer currently records
one common `checked_at` timestamp for the index and stock scan statuses; the
snapshot repeats that actual scan timestamp for each status-bearing feed and
does not claim independent per-feed source timestamps.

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
   evidence and explicitly authorize the repair source/procedure. Keep the
   dashboard marked unavailable until a valid publication is restored.
5. After the authorized repair, dispatch the live-scan workflow and verify
   that publication succeeds, the snapshot ID sequence is valid, the hash
   validates, and the new commit is visible. Record the recovery in the issue.

Never add a second writer, bypass `store.locked()`, suppress the failure, or
make the renderers write/repair snapshot data.
