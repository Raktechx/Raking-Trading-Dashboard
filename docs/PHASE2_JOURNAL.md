# Paper journal (P2-D, staging)

`build_journal(snapshot, root, now=...)` consumes the validated public staging
snapshot and the explicitly allowlisted `data/live_state.json` index underlying
OHLC arrays. The journal is a read-only view, not a new ledger. It projects exact
MFE/MAE, recorded time, close reason, fees, adverse modeled slippage and modeled
net separately for each cohort. Missing premium paths remain null. For historical
rule version 2026-12-21a only, an unblocked recorded index/stock result may have a
grade mismatch or a same-session close later than its recorded policy. These
are discrepancies, not proof of a trader mistake. An ignored stop is not
assessable from modeled exits alone. Counts include the evaluable denominator.

Review selects the latest prior actually recorded ledger entry session and
only matching index bars within 15 minutes of recorded entry/exit times. It
exposes observed source dates and missing windows; these are underlying futures
OHLC, **not** premium candles or verified fills. No historical bar download,
synthetic replay, or strategy evaluation is made.

The browser global `RakingPhase2Journal` (also Node CommonJS for offline tests)
provides `validate(value)`, `importJSON(text)`, `exportJSON(value)`,
`load(storage)`, `save(value, storage)`, `renderText(node, text)`, `TAGS` and
`KEY`. Exact JSON format: `{"version":1,"entries":[{"id":"record-id","note":"...",
"tags":["trend"]}]}`. At most 500 entries, 2,000 characters per note and 500 kB
UTF-8 total. Tags use fixed descriptive taxonomy; notes are displayed using
textContent, not HTML. The caller supplies an explicit import file and decides
whether to replace local storage; no import is saved automatically. No remote
sync, account, server save, Telegram, code execution, or secret fields. Notes are
personal local browser data and not encrypted; avoid storing sensitive data.
