"""Keep the offline test suite offline, including incidental calendar lookups."""
from urllib.parse import urlsplit

import pytest
import requests


@pytest.fixture(autouse=True)
def offline_http(monkeypatch):
    """Mocked provider functions remain usable. Unmocked remote HTTP never leaves tests."""
    original = requests.sessions.Session.request

    def guarded(session, method, url, *args, **kwargs):
        host = urlsplit(str(url)).hostname
        if host not in {"localhost", "127.0.0.1", "::1"}:
            raise requests.ConnectionError("Offline tests prohibit external HTTP")
        return original(session, method, url, *args, **kwargs)

    monkeypatch.setattr(requests.sessions.Session, "request", guarded)
