"""Scanner guard (not named watchdog: that name hides the library Streamlit needs): if the live scan data is stale during market hours, tell Telegram and restart the scan once.

Run by .github/workflows/watchdog.yml every 10 minutes. Uses only the Telegram secrets and the workflow's own token."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pandas as pd

from raking import config, holidays, notify

FIRST, SECOND = (15, 30), (60, 75)   # minutes stale: first alert + restart, one reminder


def main() -> int:
    now = pd.Timestamp.now(tz=config.TZ)
    hm = now.strftime("%H:%M")
    if now.weekday() > 4 or not ("09:30" <= hm <= "15:35"):
        return 0
    if holidays.closed("NSE", now.to_pydatetime()):
        return 0
    upd, age = None, 999.0
    try:
        upd = json.loads((config.DATA_DIR / "live_state.json").read_text(encoding="utf-8")).get("updated")
        stamp = pd.Timestamp(upd)
        if stamp.tzinfo is None:
            stamp = stamp.tz_localize(config.TZ)
        else:
            stamp = stamp.tz_convert(config.TZ)
        age = max(0.0, (now - stamp).total_seconds() / 60)
    except (OSError, ValueError, TypeError):
        pass
    print(f"{hm} IST: scan data is {age:.0f} min old")
    first, second = FIRST[0] <= age < FIRST[1], SECOND[0] <= age < SECOND[1]
    if not (first or second):
        return 0
    notify.send(f"⚠️ <b>SCANNER STALLED</b>\\nNo scan update for {age:.0f} min (since {str(upd)[11:16] if age < 900 else '?'}).\\n"
                + ("Restarting it now." if first else "Still not updating - please check GitHub Actions."))
    if first:
        env = {**os.environ}
        dispatch = subprocess.run(
            ["gh", "workflow", "run", "scan.yml", "--ref", "main"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if getattr(dispatch, "returncode", 0) != 0:
            notify.send("⚠️ <b>SCANNER RESTART FAILED</b>\nThe stale scanner recovery run could not be dispatched.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
