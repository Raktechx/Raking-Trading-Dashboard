"""Trade record and Playbook destinations only consume the validated view."""
from datetime import datetime, timezone
from html import escape

from raking.dashboard_bookmarks import PLAYBOOK_URL, WORKBOOK_URL, trade_record_rows
from raking.dashboard_data import build_dashboard_view
from raking.dashboard_static import render_static_page
from raking.snapshot import build_snapshot


def test_trade_records_and_playbook_are_read_only():
    a = {'id': 'a', 'day': '2026-12-01', 'signal_time': '10:00', 'group': 'INDEX', 'result': 'TP', 'r': 2}
    b = {'id': 'b', 'day': '2026-12-02', 'signal_time': '09:50', 'group': 'STOCK', 'result': 'OPEN',
         'block_reason': 'filter', 'tg_state': 'failed'}
    snapshot = build_snapshot({'a': a, 'b': b}, generated_at='2026-12-02T10:00:00+00:00', rules_version='v1', sequence=1)
    view = build_dashboard_view(snapshot, now=datetime(2026, 12, 2, 10, 1, tzinfo=timezone.utc))
    rows = trade_record_rows(view)
    assert len(rows) == 2
    assert rows[0]['Cohort'] == 'Blocked' and rows[0]['Alert delivery'] == 'failed'
    assert rows[1]['Cohort'] == 'Unblocked' and rows[1]['Alert delivery'] == 'Unknown'
    assert rows[1]['Result delivery'] == 'Unknown' and rows[1]['Rules version'] == 'Unknown'
    assert rows[1]['Recorded R'] == '+2.00'
    page = render_static_page(view)
    for fragment in ["id='trades-heading'", "id='playbook-heading'", "['trd','reports']", "['pbk','health']",
                     escape(PLAYBOOK_URL), escape(WORKBOOK_URL), "historical Excel report", "not current or verified"]:
        assert fragment in page


def test_missing_and_empty_distinct():
    assert trade_record_rows({'status': 'unavailable', 'option_records': []}) is None
    assert trade_record_rows({'status': 'ok'}) is None
    assert trade_record_rows({'status': 'ok', 'option_records': []}) == []
    assert trade_record_rows({'status': 'ok', 'option_records': [{'block_reason': 4}]}) is None
