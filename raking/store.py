"""Fixed signal store. Once a signal is saved for (day, index) its numbers never change.
Also keeps an Excel log of every signal and its final result."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import time
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Any, Callable, Iterator

try:
    import fcntl
except ImportError:  # pragma: no cover - POSIX production runners use fcntl
    fcntl = None


from . import config

STORE = config.DATA_DIR / "signals.json"
LOG_XLSX = config.DATA_DIR / "signal_log.xlsx"

_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()
_LOCAL = threading.local()


class LockTimeout(TimeoutError):
    """Only raised when state lock acquisition times out."""


@contextmanager
def locked(path: Path | None = None, timeout: float | None = None) -> Iterator[None]:
    """Serialize a complete read/modify/write cycle; optionally bound lock acquisition."""
    if fcntl is None:
        raise RuntimeError("POSIX fcntl is required for state serialization; multiprocess safety unavailable")
    path = path or STORE
    key = str(path.resolve())
    with _LOCKS_GUARD:
        thread_lock = _LOCKS.setdefault(key, threading.RLock())
    deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
    acquired = thread_lock.acquire() if deadline is None else thread_lock.acquire(
        timeout=max(0.0, deadline - time.monotonic()))
    if not acquired:
        raise LockTimeout(f"timed out waiting for state lock: {path.name}")
    held = getattr(_LOCAL, "held", set())
    if key in held:  # save/load may be called inside a serialized scan
        try:
            yield
        finally:
            thread_lock.release()
        return
    fd = None
    try:
        lock_dir = Path(tempfile.gettempdir()) / "raking-state-locks"
        lock_path = lock_dir / f"{hashlib.sha256(key.encode('utf-8')).hexdigest()}.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        if fcntl is not None:
            if deadline is None:
                fcntl.flock(fd, fcntl.LOCK_EX)
            else:
                while True:
                    try:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise LockTimeout(f"timed out waiting for process state lock: {path.name}")
                        time.sleep(min(0.01, remaining))
        held.add(key)
        _LOCAL.held = held
        try:
            yield
        finally:
            held.remove(key)
            _LOCAL.held = held
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        if fd is not None:
            os.close(fd)
        thread_lock.release()


def serialized(path_resolver: Callable[..., Path] | None = None, timeout: float | None = None, on_timeout: Any = None) -> Callable:
    """Decorate a state transaction; optionally fail fast with a safe fallback."""
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            path = path_resolver(args, kwargs) if path_resolver else STORE
            try:
                with locked(path, timeout=timeout):
                    return fn(*args, **kwargs)
            except LockTimeout:
                if on_timeout is None:
                    raise
                print(f"  WARN {fn.__name__} skipped: state lock busy after {timeout:.2f}s",
                      file=sys.stderr)
                return on_timeout() if callable(on_timeout) else on_timeout
        return wrapped
    return decorate



DEMO_STORE = config.DATA_DIR / "demo_signals.json"
DEMO_XLSX = config.DATA_DIR / "demo_signal_log.xlsx"


class StoreCorrupt(RuntimeError):
    """The signal file exists but cannot be read. Never treated as empty: open trades must not vanish quietly."""


def load(path: Path | None = None) -> dict:
    """Read the signal store under its lock; reject corrupt state instead of returning empty."""
    path = path or STORE
    with locked(path):
        if path.exists():
            try:
                raw = path.read_bytes()
                text = raw.decode("utf-8")
            except (OSError, UnicodeDecodeError) as e:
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
            bad = path.with_suffix(f".bad-{datetime.now().strftime('%Y%m%d-%H%M%S')}")
            bad.write_text(text, encoding="utf-8")
            raise StoreCorrupt(f"{path.name} is corrupt ({err}); copy kept as {bad.name}")
        return {}


def save(data: dict, path: Path | None = None) -> None:
    """Persist signal records to the supplied store path under its lock."""
    path = path or STORE
    if not isinstance(data, dict):
        raise TypeError("state must be a JSON object")
    with locked(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex}.tmp")
        try:
            with tmp.open("x", encoding="utf-8") as stream:
                json.dump(data, stream, indent=2, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            tmp.replace(path)
            try:
                dir_fd = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
            except OSError:  # directory fsync is not supported on every filesystem
                pass
        finally:
            try:
                tmp.unlink()
            except FileNotFoundError:
                pass


def active(data: dict) -> dict:
    """Signals that were really sent (without those blocked by the quality pre-check)."""
    return {k: s for k, s in data.items() if not s.get("blocked")}


def blocked(data: dict) -> dict:
    """Select blocked records from the signal store."""
    return {k: s for k, s in data.items() if s.get("blocked")}


def today_signals(data: dict, day: str, idx: str | None = None, include_blocked: bool = False) -> list[dict]:
    """Return records from one date, optionally filtered by instrument and block status."""
    out = [s for s in data.values() if s.get("day") == day and (idx is None or s.get("index") == idx)
           and (include_blocked or not s.get("blocked"))]
    return sorted(out, key=lambda s: s["signal_time"])


def add_if_new(data: dict, sig: dict) -> bool:
    """Insert a signal if its key is not present."""
    if sig["id"] in data:
        return False          # already fixed - never overwrite
    data[sig["id"]] = sig
    return True


def update_result(data: dict, k: str, res: dict) -> bool:
    """Update an existing non-final record when its outcome changes."""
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
