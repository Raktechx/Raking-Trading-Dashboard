import ai_review
import io
import urllib.error


DIFF = """diff --git a/raking/x.py b/raking/x.py
+++ b/raking/x.py
+TOKEN = "123456789:ABCdefGHIjklMNOpqrSTUvwxYZ012345678"
+x = 1
diff --git a/data/live_state.json b/data/live_state.json
+{"secret": "should never be sent"}
diff --git a/.env b/.env
+KEY=abc
"""


def test_filter_keeps_code_masks_secrets_drops_data():
    out = ai_review.filter_diff(DIFF)
    assert "raking/x.py" in out and "x = 1" in out
    assert "ABCdefGHI" not in out and "***" in out
    assert "should never be sent" not in out and "KEY=abc" not in out
    assert out.count("left out") == 2


def test_enabled_needs_key_and_listing(monkeypatch):
    for k in ai_review.KEYS.values():
        monkeypatch.delenv(k, raising=False)
    monkeypatch.delenv("AI_REVIEW_MODELS", raising=False)
    assert ai_review.enabled() == []
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert ai_review.enabled() == []                       # keys alone do nothing: the model must be listed
    monkeypatch.setenv("AI_REVIEW_MODELS", "unknown")
    assert ai_review.enabled() == []
    monkeypatch.setenv("AI_REVIEW_MODELS", "gemini")
    assert ai_review.enabled() == ["gemini"]


def test_gemini_review_does_not_claim_team_consensus():
    text = ai_review.render({"gemini": "No issues found."})
    assert "Team consensus: pending" in text
    assert all(name in text for name in ("Grok", "ChatGPT", "Meta Muse"))
    assert "does not approve, push, or merge" in text
    assert "No review keys" in ai_review.render({})


def test_plain_long_names_are_not_masked():
    name = "def test_filter_keeps_code_masks_secrets_drops_data():"
    assert ai_review.mask(name) == name
    assert "***" in ai_review.mask("key = Abc123Def456Ghi789Jkl012Mno345Pqr678Stu901Vwx")


def test_filter_diff_respects_smaller_total_limit():
    diff = "".join(
        f"diff --git a/raking/{i}.py b/raking/{i}.py\n+++ b/raking/{i}.py\n+" + "x" * 4000 + "\n"
        for i in range(10)
    )
    filtered = ai_review.filter_diff(diff)
    assert len(filtered) <= ai_review.MAX_TOTAL
    assert "[remaining files left out: size cap]" in filtered
    assert "[... file diff cut ...]" in filtered


def test_post_retries_timeout_once(monkeypatch):
    calls = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return b'{"ok": true}'

    def urlopen(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise TimeoutError()
        return Response()

    monkeypatch.setattr(ai_review.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(ai_review.time, "sleep", lambda _: None)
    assert ai_review._post("https://example.test", {}, {}) == {"ok": True}
    assert len(calls) == 2


def test_post_retries_transient_http_error_once_without_response_body(monkeypatch):
    calls = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return b'{"ok": true}'

    def urlopen(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise urllib.error.HTTPError(
                "https://example.test", 503, "Unavailable", {}, io.BytesIO(b"private-secret-body")
            )
        return Response()

    monkeypatch.setattr(ai_review.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(ai_review.time, "sleep", lambda _: None)
    assert ai_review._post("https://example.test", {}, {}) == {"ok": True}
    assert len(calls) == 2


def test_post_does_not_log_http_response_body(monkeypatch):
    calls = []

    def urlopen(*args, **kwargs):
        calls.append(1)
        raise urllib.error.HTTPError(
            "https://example.test", 503, "Unavailable", {}, io.BytesIO(b"private-secret-body")
        )

    monkeypatch.setattr(ai_review.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(ai_review.time, "sleep", lambda _: None)
    try:
        ai_review._post("https://example.test", {}, {})
    except RuntimeError as exc:
        assert str(exc) == "HTTP 503"
        assert "private-secret-body" not in str(exc)
        assert len(calls) == 2
    else:
        raise AssertionError("Expected HTTP failure")
