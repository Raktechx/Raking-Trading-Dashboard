"""Monthly recorded-outcome cohort coverage, independent of monetary metrics."""
from copy import deepcopy
from datetime import datetime, timezone

import pytest

from raking.dashboard_data import build_dashboard_view
from raking.dashboard_recorded import OUTCOME_COLUMNS, recorded_outcome_rows
from raking.dashboard_static import render_static_page
from raking.snapshot import build_snapshot


def record(day='2026-12-01', result='TP', reason=None, r=1, version='v1'):
    return {'day': day, 'result': result, 'block_reason': reason, 'r': r, 'rules_version': version}


def test_counted_cohorts_are_separate_and_missing_r_not_zero():
    records = [record(), record(result='SL', r=-1, version=None),
               record(result='TIME', reason=' filter ', r=None),
               record(result='unrecognized', reason='filter', r=0),
               record(day='2026-11-30', r=2)]
    view = {'status': 'stale', 'closed_trades': records}
    original = deepcopy(view)
    rows = recorded_outcome_rows(view)
    assert rows == [
        dict(zip(OUTCOME_COLUMNS, ('2026-12', 'Unblocked', 2, 1, 1, 0, 0, 2, '+0.00', 1))),
        dict(zip(OUTCOME_COLUMNS, ('2026-12', 'Blocked', 2, 0, 0, 1, 1, 1, 'Unavailable', 0))),
        dict(zip(OUTCOME_COLUMNS, ('2026-11', 'Unblocked', 1, 1, 0, 0, 0, 1, '+2.00', 0))),
    ]
    assert view == original
    assert rows == recorded_outcome_rows({'status': 'ok', 'closed_trades': list(reversed(records))})
    assert 'Recorded outcomes (not net P&amp;L)' in render_static_page(view)


@pytest.mark.parametrize('bad_r', [True, False, '1', None, float('nan'), float('inf'), 10**1000])
def test_invalid_r_preserves_count_but_withholds_sum(bad_r):
    row = recorded_outcome_rows({'status': 'ok', 'closed_trades': [record(r=bad_r)]})[0]
    assert row['Closed records'] == 1 and row['With recorded R'] == 0
    assert row['Recorded R sum'] == 'Unavailable'


@pytest.mark.parametrize('view', [None, {}, {'status': 'unavailable', 'closed_trades': []},
                                  {'status': 'ok'}, {'status': 'ok', 'closed_trades': [record(day='2026-02-30')]},
                                  {'status': 'ok', 'closed_trades': [record(result='OPEN')]},
                                  {'status': 'ok', 'closed_trades': [record(reason=3)]}])
def test_invalid_is_unavailable_not_empty(view):
    assert recorded_outcome_rows(view) is None


def test_valid_empty_and_legacy_missing_reason():
    assert recorded_outcome_rows({'status': 'ok', 'closed_trades': []}) == []
    row = record()
    del row['block_reason']
    assert recorded_outcome_rows({'status': 'ok', 'closed_trades': [row]})[0]['Cohort'] == 'Unblocked'


def test_valid_snapshot_coverage_and_no_pnl_inference():
    a, b = record(r=0), record(reason='blocked', result='SL', r=-1)
    saved = {k: {**row, 'id': k, 'group': 'INDEX'} for k, row in [('a', a), ('b', b)]}
    snapshot = build_snapshot(saved, rules_version='v1', sequence=1,
                              generated_at='2026-12-01T10:00:00+00:00')
    view = build_dashboard_view(snapshot, now=datetime(2026, 12, 1, 10, 1, tzinfo=timezone.utc))
    rows = recorded_outcome_rows(view)
    assert [row['Cohort'] for row in rows] == ['Unblocked', 'Blocked']
    assert [row['Recorded R sum'] for row in rows] == ['+0.00', '-1.00']
    assert view['net_pnl'] is None and view['net_pnl_trade_count'] == 0


def _outcomes_app(view):
    from raking.dashboard_streamlit import _recorded_outcomes
    _recorded_outcomes(view)


def test_real_streamlit_dataframe_and_static_table_match():
    import sys
    from html.parser import HTMLParser
    from streamlit.testing.v1 import AppTest

    class Tables(HTMLParser):
        def __init__(self):
            super().__init__()
            self.tables = []
            self.table = self.row = self.cell = None

        def handle_starttag(self, tag, attrs):
            if tag == 'table':
                self.table = []
            elif self.table is not None and tag == 'tr':
                self.row = []
            elif self.row is not None and tag in ('th', 'td'):
                self.cell = ''

        def handle_data(self, text):
            if self.cell is not None:
                self.cell += text

        def handle_endtag(self, tag):
            if tag in ('th', 'td') and self.cell is not None:
                self.row.append(self.cell)
                self.cell = None
            elif tag == 'tr' and self.row is not None:
                self.table.append(self.row)
                self.row = None
            elif tag == 'table' and self.table is not None:
                self.tables.append(self.table)
                self.table = None

    view = {'status': 'stale', 'closed_trades': [
        record(), record(result='SL', reason='blocked', r=None),
        record(day='2026-11-30', result='TIME', r=0),
    ]}
    expected = recorded_outcome_rows(view)
    parser = Tables()
    parser.feed(render_static_page(view))
    table = next(t for t in parser.tables if t[0] == list(OUTCOME_COLUMNS))
    assert table[1:] == [[str(row[key]) for key in OUTCOME_COLUMNS] for row in expected]
    previous_main = sys.modules['__main__']
    try:
        app = AppTest.from_function(_outcomes_app, args=(view,)).run()
    finally:
        sys.modules['__main__'] = previous_main
    assert not app.exception
    assert app.dataframe[0].value.to_dict('records') == expected
