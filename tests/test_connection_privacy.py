"""The manual connection diagnostic never echoes a provider exception."""
import test_connection


def test_provider_error_redacted(monkeypatch, capsys):
    marker = "mock-sensitive-provider-detail"
    sent = []
    monkeypatch.setattr(test_connection.config, "upstox_token", lambda: "mock-token")

    def fail():
        raise RuntimeError(marker)

    monkeypatch.setattr(test_connection, "Upstox", fail)
    monkeypatch.setattr(test_connection.notify, "send", lambda text: sent.append(text) or True)
    assert test_connection.main() == 1
    assert marker not in capsys.readouterr().out
    assert marker not in sent[0]
    assert "connection or data check failed" in sent[0]
