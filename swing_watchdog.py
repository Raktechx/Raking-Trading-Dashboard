"""Swing watchdog, run by the always-on scan job outside market hours.

If the daily swing scan has not yet processed the last finished NSE session (GitHub skipped or delayed
all its timers), start it now. A run already queued or running is left alone. No token is printed.
"""
from __future__ import annotations

import json
import subprocess

import pandas as pd

from pullback_alerts import PATH, last_session
from raking import config


def main() -> None:
    now = pd.Timestamp.now(tz=config.TZ)
    sess = last_session(now)
    if sess is None:
        return
    try:
        done = json.loads(PATH.read_text(encoding="utf-8")).get("last_bar")
    except (OSError, ValueError):
        done = None
    if done == sess:
        print(f"Swing scan already done for {sess}.")
        return
    busy = subprocess.run(["gh", "run", "list", "--workflow", "swing.yml", "--limit", "5", "--json", "status",
                           "-q", '[.[] | select(.status != "completed")] | length'],
                          capture_output=True, text=True)
    if busy.returncode == 0 and busy.stdout.strip() not in ("", "0"):
        print("Swing scan is already queued or running.")
        return
    started = subprocess.run(["gh", "workflow", "run", "swing.yml", "--ref", "main"], capture_output=True, text=True)
    print(f"Swing scan missing for {sess} (last done {done}): " + ("started it." if started.returncode == 0
                                                                   else "could not start it."))


if __name__ == "__main__":
    main()
