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
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setenv("GEMINI_API_KEY", "y")
    assert ai_review.enabled() == []                       # keys alone do nothing: the model must be listed
    monkeypatch.setenv("AI_REVIEW_MODELS", "groq")
    assert ai_review.enabled() == ["groq"]
    monkeypatch.setenv("AI_REVIEW_MODELS", "groq, gemini")
    assert set(ai_review.enabled()) == {"groq", "gemini"}


def test_chair_and_render_with_stub(monkeypatch):
    monkeypatch.setattr(ai_review, "ask", lambda n, p: f"{n} says ok")
    res = {"groq": "No issues found.", "gemini": "_Could not run: HTTP 429_"}
    chair, summary = ai_review.chair_summary(res)
    assert chair == "groq" and "groq says ok" in summary          # a failed model is never the chair
    text = ai_review.render(res, chair, summary)
    assert "Team decision" in text and "Groq" in text and "Advisory only" in text
    assert "No review keys" in ai_review.render({}, "", "")


def test_plain_long_names_are_not_masked():
    name = "def test_filter_keeps_code_masks_secrets_drops_data():"
    assert ai_review.mask(name) == name
    assert "***" in ai_review.mask("key = Abc123Def456Ghi789Jkl012Mno345Pqr678Stu901Vwx")
