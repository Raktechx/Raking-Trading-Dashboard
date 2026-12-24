"""Telegram alerts (free). Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in Settings / .env."""
from __future__ import annotations

import html
from contextlib import contextmanager
from typing import Iterator

import re

import requests

from . import config, telegram_format



def _creds() -> tuple[str, str]:
    """Clean up pasted values: drop quotes, spaces or a 'bot' prefix around the token."""
    raw = re.sub(r"\s+", "", config.env("TELEGRAM_BOT_TOKEN"))
    m = re.search(r"\d{6,12}:[A-Za-z0-9_-]{30,}", raw)
    chat = re.sub(r"[^0-9-]", "", config.env("TELEGRAM_CHAT_ID"))
    return (m.group(0) if m else raw), chat


OUTCOME = {"last": "skipped"}   # last send: ok | rejected (Telegram said no) | unknown (timeout/network: may have arrived) | skipped
_REPEAT = {"on": False}


@contextmanager
def repeating(on: bool = True) -> Iterator[None]:
    """While active, every message starts with a 'Repeat' line so a possible duplicate is clearly marked."""
    old = _REPEAT["on"]
    _REPEAT["on"] = on
    try:
        yield
    finally:
        _REPEAT["on"] = old


def send(text: str) -> bool:
    """Attempt Telegram delivery and return whether it succeeded."""
    OUTCOME["last"] = "skipped"
    tok, chat = _creds()
    if not tok or not chat:
        return False
    if _REPEAT["on"]:
        text = "🔁 <b>Repeat</b> (the first send was not confirmed)\n" + text
    OUTCOME["last"] = "unknown"
    try:
        url = f"https://api.telegram.org/bot{tok}/sendMessage"
        r = requests.post(url, json={"chat_id": chat, "text": text, "parse_mode": "HTML",
                                     "disable_web_page_preview": True}, timeout=15)
        if not r.ok and r.status_code == 400:
            # formatting problem -> never lose the alert: send it again as plain text
            plain = html.unescape(re.sub(r"</?(b|i|pre|code)>", "", text))
            r = requests.post(url, json={"chat_id": chat, "text": plain,
                                         "disable_web_page_preview": True}, timeout=15)
        if not r.ok:
            print("Telegram send failed:", r.status_code)
        OUTCOME["last"] = "ok" if r.ok else "rejected"
        return r.ok
    except requests.RequestException:
        return False   # outcome stays "unknown": the message may have arrived


def _rs(x) -> str:
    """Compatibility price format used by the existing scan summary."""
    return telegram_format._rs(x)


def wants_signal_alert(s: dict) -> bool:
    """False for signals that are never sent (Weak stock tier)."""
    return telegram_format.wants_signal_alert(s)


def signal_alert(s: dict) -> bool:
    """Render and deliver an existing entry alert; Weak never sends."""
    text = telegram_format.format_signal_alert(s)
    if text is None:
        OUTCOME["last"] = "skipped"
        return False
    return send(text)


def result_alert(s: dict) -> bool:
    """Render and deliver using the existing read-only, costed paper ledger model."""
    net = None
    try:
        from .paper_ledger import build_paper_ledger
        key = s.get("id")
        if isinstance(key, str):
            row = build_paper_ledger({key: s})[key]
            net = row["net_pnl"]
    except (ValueError, TypeError, KeyError, OverflowError):
        pass  # malformed legacy source: display recorded gross or unavailable

    text = telegram_format.format_result_alert(s, net)
    if text is None:
        OUTCOME["last"] = "skipped"
        return False
    return send(text)
