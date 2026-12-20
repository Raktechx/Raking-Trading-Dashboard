"""Fixed signal store. Once a signal is saved for (day, index) its numbers never change.
Also keeps an Excel log of every signal and its final result."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path


from . import config

STORE = config.DATA_DIR / "signals.json"
LOG_XLSX = config.DATA_DIR / "signal_log.xlsx"


DEMO_STORE = config.DATA_DIR / "demo_signals.json"
DEMO_XLSX = config.DATA_DIR / "demo_signal_log.xlsx"


class StoreCorrupt(RuntimeError):
    """The signal file exists but cannot be read. Never treated as empty: open trades must not vanish quietly."""


def load(path: Path | None = None) -> dict:
    path = path or STORE
    if path.exists():
        try:
            raw = path.read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError) as e:   # unreadable file or broken text: keep the evidence, stop loudly
            bad = path.with_suffix(f".bad-{datetime.now().strftime('%Y%m%d-%H%M%S')}")
            try:
                bad.write_bytes(path.read_bytes())
            except OSError:
                pass
            raise StoreCorrupt(f"{path.name} cannot be read ({e})") from e
        err = None
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                return data
            err = f"top level is {type(data).__name__}, expected an object"
        except json.JSONDecodeError as e:
            err = str(e)
        bad = path.with_suffix(f".bad-{datetime.now().strftime('%Y%m%d-%H%M%S')}")   # one copy per failure
        bad.write_text(text, encoding="utf-8")
        raise StoreCorrupt(f"{path.name} is corrupt ({err}); copy kept as {bad.name}")
    return {}


def save(data: dict, path: Path | None = None) -> None:
    path = path or STORE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def active(data: dict) -> dict:
    """Signals that were really sent (without those blocked by the quality pre-check)."""
    return {k: s for k, s in data.items() if not s.get("blocked")}


def blocked(data: dict) -> dict:
    return {k: s for k, s in data.items() if s.get("blocked")}


def today_signals(data: dict, day: str, idx: str | None = None, include_blocked: bool = False) -> list[dict]:
    out = [s for s in data.values() if s.get("day") == day and (idx is None or s.get("index") == idx)
           and (include_blocked or not s.get("blocked"))]
    return sorted(out, key=lambda s: s["signal_time"])


def add_if_new(data: dict, sig: dict) -> bool:
    if sig["id"] in data:
        return False          # already fixed - never overwrite
    data[sig["id"]] = sig
    return True


def update_result(data: dict, k: str, res: dict) -> bool:
    s = data.get(k)
    if not s or s.get("result") in ("TP", "SL", "TIME"):
        return False
    if res.get("result") and res["result"] != s.get("result"):
        s.update(res)
        return True
    return False


def write_excel(data: dict, path: Path | None = None) -> Path:
    """Excel log for analysis: Signals, Summary and breakdowns (instrument, side, hour, weekday, day)."""
    from .analysis import excel
    path = path or LOG_XLSX
    try:
        excel(data, path)
    except PermissionError:   # file open in Excel
        pass
    return path
