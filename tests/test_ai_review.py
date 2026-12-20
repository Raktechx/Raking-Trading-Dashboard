import ai_review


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
