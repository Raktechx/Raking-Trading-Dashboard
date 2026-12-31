from datetime import datetime


from raking.phase2_journal import _chart, _mistakes, build_journal
from raking.staging_snapshot import build_staging_snapshot

NOW = datetime.fromisoformat("2026-12-24T06:30:00+00:00")


def test_empty_journal(tmp_path):
    journal = build_journal(build_staging_snapshot({}, generated_at=NOW), tmp_path, now=NOW)
    assert journal["trades"] == []
    assert all(r["count"] == r["evaluable"] == 0 for r in journal["mistakes"])
    assert journal["review"]["requested_day"] is None


def test_mistakes_are_version_and_cohort_scoped():
    row = dict(group="INDEX", cohort="unblocked-recorded", rules_version="2026-12-21a",
               grade="B", status="CLOSED", entry_day="2026-12-21", exit_day="2026-12-21", exit_time="15:16")
    assert _mistakes(row) == (["wrong_grade", "late_exit"], ["wrong_grade", "late_exit"])
    for change in (dict(rules_version=None), dict(cohort="blocked-counterfactual"), dict(group="SWING")):
        assert _mistakes({**row, **change}) == ([], [])
    assert _mistakes({**row, "grade": "A", "exit_time": "15:15"})[0] == []


def test_chart_projection_rejects_bad_data_and_future():
    chart = dict(bar_close=["2026-12-24 10:00"], open=[100], high=[101], low=[99], close=[100])
    assert len(_chart(chart, now=NOW)) == 1
    for patch in (dict(high=[90]), dict(low=[True]), dict(bar_close=["2026-12-24 15:25"]), dict(close=[])):
        assert _chart({**chart, **patch}, now=NOW) == []



