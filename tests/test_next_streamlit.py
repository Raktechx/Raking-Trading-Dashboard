"""Staging Streamlit renderer has no live side effects; native AppTest checks."""
import csv
import io
import sys

import pytest
from streamlit.testing.v1 import AppTest

from raking.next_streamlit import SECTION_IDS, SECTION_TITLES, csv_bytes


@pytest.fixture(autouse=True)
def restore_main_module():
    """AppTest installs a script __main__; restore before multiprocessing tests."""
    previous = sys.modules["__main__"]
    try:
        yield
    finally:
        sys.modules["__main__"] = previous


def app_body(view):
    from raking.next_streamlit import render_view
    render_view(view)


def synthetic():
    sections = [{"id": sid, "title": title, "description": "Recorded only", "metrics": [
        {"label": sid + " count", "value": 0, "detail": "Model count"},
        {"label": sid + " net", "value": None},
    ], "tables": [], "notes": [], "charts": []} for sid, title in zip(SECTION_IDS, SECTION_TITLES)]
    sections[1]["tables"] = [{"title": "Signals table", "columns": ["Symbol", "Grade", "Net"],
                              "rows": [["NIFTY", "A", -10.5], ["BANKNIFTY", "B", None], ["=FORMULA()", "A", 0]]}]
    sections[2]["charts"] = [{"title": "Model curve", "points": [{"label": "a", "value": 1},
                                                                {"label": "b", "value": 2}]}]
    return {"meta": {"status": "ok", "freshness": "stale", "generated_at": "2026-12-24T09:00:00+05:30",
                     "source_observed_at": None, "version": 2}, "sections": sections}


def _app(view):
    previous = sys.modules["__main__"]
    try:
        return AppTest.from_function(app_body, args=(view,)).run()
    finally:
        sys.modules["__main__"] = previous


def test_seven_tabs_and_metric_parity_no_missing_zero():
    view = synthetic()
    app = _app(view)
    assert not app.exception
    assert [t.label for t in app.tabs] == list(SECTION_TITLES)
    expected = [(m["label"], "Unavailable" if m["value"] is None else str(m["value"]))
                for section in view["sections"] for m in section["metrics"]]
    assert [(m.label, m.value) for m in app.metric] == expected
    assert any("Stale staging snapshot" in item.value for item in app.warning)
    assert any("Model count" == item.value for item in app.caption)
    assert app.dataframe[0].value.to_dict("split")["data"] == [
        ["NIFTY", "A", "-10.5"], ["BANKNIFTY", "B", "Unavailable"], ["'=FORMULA()", "A", "0"]]


def test_search_filters_only_table_and_light_theme():
    app = _app(synthetic())
    app.text_input(key="next-signals-0-search").set_value("BANK").run()
    assert not app.exception
    assert app.dataframe[0].value.to_dict("split")["data"] == [["BANKNIFTY", "B", "Unavailable"]]
    assert app.metric[2].value == "0"
    app.selectbox(key="next-theme").set_value("Light").run()
    assert not app.exception
    assert app.selectbox(key="next-theme").value == "Light"


def test_missing_data_error_uses_tabs_no_fabricated_metric():
    app = _app({"meta": {"status": "unavailable", "freshness": "unavailable"}, "sections": []})
    assert not app.exception
    assert [t.label for t in app.tabs] == list(SECTION_TITLES)
    assert any("Staging data unavailable" in e.value for e in app.error)
    assert not app.metric


def test_formula_safe_export_and_numeric_value_preserved():
    data = csv_bytes(["=Header", "Value"], [["@cmd", -22.5], [" +unsafe", None],
                                               ["\t=unsafe", 0], ["＝unsafe", -1]])
    rows = list(csv.reader(io.StringIO(data.decode())))
    assert rows == [["'=Header", "Value"], ["'@cmd", "-22.5"], ["' +unsafe", "Unavailable"],
                    ["'\t=unsafe", "0"], ["'＝unsafe", "-1"]]
