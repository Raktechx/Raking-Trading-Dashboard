"""Compare monthly cells against the report display rules in PR #103."""
import html
import re
import sys

import pytest
from streamlit.testing.v1 import AppTest

from raking.dashboard_static import _monthly_report


def _app(rows):
    from raking.dashboard_streamlit import _reports
    _reports({"closed_trades": rows})


def _run_app(rows):
    # Spawned workers must import pytest, not Streamlit's temporary script.
    previous_main = sys.modules["__main__"]
    try:
        return AppTest.from_function(_app, args=(rows,)).run()
    finally:
        sys.modules["__main__"] = previous_main


@pytest.mark.parametrize("values,expected", [
    pytest.param([10.25, -5] * 9 + [10.25], ("₹+57.50", "TOO SMALL", "TOO SMALL"), id="19"),
    pytest.param([10.25, -5] * 10, ("₹+52.50", "50.0%", "2.05"), id="20"),
    pytest.param([1] * 20, ("₹+20.00", "100.0%", "Unavailable"), id="no-loss"),
    pytest.param([0] * 20, ("₹+0.00", "0.0%", "Unavailable"), id="zero"),
    pytest.param([-2] * 20, ("₹-40.00", "0.0%", "0.00"), id="loss-only"),
    pytest.param([1] * 19 + [None], ("Unavailable",) * 3, id="partial"),
    pytest.param([1] * 19 + [False], ("Unavailable",) * 3, id="bool"),
    pytest.param([1] * 19 + ["3"], ("Unavailable",) * 3, id="string"),
    pytest.param([1] * 19 + [float("nan")], ("Unavailable",) * 3, id="nan"),
    pytest.param([1] * 19 + [float("inf")], ("Unavailable",) * 3, id="infinity"),
    pytest.param([None] * 20, ("Unavailable",) * 3, id="missing"),
])
def test_monthly_cells(values, expected):
    rows = [{"day": "2026-12-01", "pnl_net": value} for value in values]
    previous_main = sys.modules["__main__"]
    app = _run_app(rows)
    assert sys.modules["__main__"] is previous_main
    assert not app.exception
    report = app.dataframe[0].value.iloc[0]
    assert tuple(report[k] for k in ("Net P&L", "Win rate", "Profit factor")) == expected
    cells = re.findall(r"<td>(.*?)</td>", html.unescape(_monthly_report(rows)))
    assert cells[:2] == ["2026-12", str(len(values))]
    assert tuple(cells[2:]) == expected
