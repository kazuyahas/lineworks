"""残業届の申請一覧・総務承認済み一覧への統合テスト。"""
import base64
import json
import os
from datetime import date, datetime, timezone

from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner

os.environ.setdefault('SESSION_SECRET', 'route-test-only-not-for-production')
SESSION_SECRET = os.environ['SESSION_SECRET']

from app.main import app  # noqa: E402
from app.routers import application_list, hr_approved  # noqa: E402


REQUEST_ID = 832


class FakeResult:
    def __init__(self, row=None, rows=()):
        self.row = row
        self.rows = list(rows)

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


def session_headers(user_id):
    payload = base64.b64encode(
        json.dumps({'user_id': user_id}).encode('utf-8')
    )
    cookie = TimestampSigner(SESSION_SECRET).sign(payload).decode('ascii')
    return {'cookie': f'lw_session={cookie}'}


def overtime_list_row(applicant_id='applicant'):
    return {
        'kind': 'overtime',
        'request_id': REQUEST_ID,
        'applied_at': datetime(2026, 12, 25, 12, tzinfo=timezone.utc),
        'approval_deadline': None,
        'status': 'PENDING',
        'decision_comment': None,
        'approver_name': '承認者',
        'target_date': date(2026, 12, 25),
        'subtype': None,
        'leave_days': None,
        'details': '業務内容：<script>alert(1)</script> / 理由：<b>期限対応</b>',
        'segments': None,
    }


class FakeApplicationListConnection:
    def __init__(self):
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, query, params=()):
        normalized = ' '.join(query.split())
        self.queries.append((normalized, tuple(params)))
        if normalized.startswith('SELECT count(*) AS n FROM ('):
            return FakeResult({'n': 1})
        if normalized.startswith('SELECT * FROM ('):
            return FakeResult(rows=[overtime_list_row()])
        raise AssertionError(f'Unexpected SQL: {normalized}')


def test_applicant_list_includes_overtime_edit_and_withdrawal_actions(
    monkeypatch,
):
    connection = FakeApplicationListConnection()
    monkeypatch.setenv('DATABASE_URL', 'test-database-url')
    monkeypatch.setattr(application_list, 'connect', lambda *args, **kwargs: connection)
    monkeypatch.setattr(
        application_list, 'bank_display_fields', lambda rows, uid: {}
    )
    client = TestClient(app, follow_redirects=False)
    try:
        response = client.get(
            '/apply/my?kind=overtime',
            headers=session_headers('applicant'),
        )
    finally:
        client.close()

    assert response.status_code == 200
    assert '残業届　申請番号：832' in response.text
    assert '残業日' in response.text
    assert 'action="/apply/overtime/832/withdraw"' in response.text
    assert 'href="/apply/overtime/832/edit"' in response.text
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in response.text
    assert '&lt;b&gt;期限対応&lt;/b&gt;' in response.text

    overtime_query, params = next(
        (query, params)
        for query, params in connection.queries
        if 'FROM overtime_requests r' in query
    )
    assert 'r.applicant_user_id=%s' in overtime_query
    assert params[0] == 'applicant'
    assert "r.status=%s" in overtime_query
    assert params[1] == 'PENDING'


class FakeHRConnection:
    def __init__(self):
        self.queries = []
        self.row = None
        self.rows = []
        self.list_row = {
            'request_id': REQUEST_ID,
            'applicant_user_id': 'applicant',
            'approver_user_id': 'approver',
            'applied_at': datetime(2026, 12, 25, 9, tzinfo=timezone.utc),
            'decided_at': datetime(2026, 12, 25, 10, tzinfo=timezone.utc),
        }
        self.detail_row = {
            **self.list_row,
            'status': 'APPROVED',
            'overtime_date': date(2026, 12, 25),
            'start_time': '18:00',
            'end_time': '20:00',
            'work_description': '<script>monthly close</script>',
            'overtime_reason': '締切対応',
        }

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def cursor(self):
        return self

    def execute(self, query, params=()):
        normalized = ' '.join(query.split())
        self.queries.append((normalized, tuple(params)))
        self.row = None
        self.rows = []
        if normalized.startswith('SELECT count(*) AS n FROM overtime_requests'):
            self.row = {'n': 1}
        elif normalized.startswith(
            'SELECT request_id,applicant_user_id,approver_user_id,applied_at,decided_at '
            'FROM overtime_requests'
        ):
            self.rows = [self.list_row]
        elif normalized.startswith(
            'SELECT * FROM overtime_requests WHERE request_id=%s'
        ):
            self.row = self.detail_row
        elif 'FROM workflow_users' in normalized:
            self.rows = [{'user_id': 'applicant', 'display_name': '申請者'}]
        elif 'FROM workflow_approvers' in normalized:
            self.rows = [{'user_id': 'approver', 'display_name': '承認者'}]
        else:
            raise AssertionError(f'Unexpected SQL: {normalized}')
        return self

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


def test_overtime_appears_in_hr_approved_list_and_detail_is_escaped(
    monkeypatch,
):
    connection = FakeHRConnection()
    monkeypatch.setenv('HR_USER_IDS', 'hr')
    monkeypatch.setenv('DATABASE_URL', 'test-database-url')
    monkeypatch.setattr(hr_approved, 'connect', lambda *args, **kwargs: connection)
    monkeypatch.setattr(hr_approved, 'auth', lambda request: None)
    client = TestClient(app, follow_redirects=False)
    try:
        list_response = client.get(
            '/apply/hr/approved?kind=overtime',
            headers=session_headers('hr'),
        )
        detail_response = client.get(
            f'/apply/hr/approved/overtime/{REQUEST_ID}',
            headers=session_headers('hr'),
        )
    finally:
        client.close()

    assert list_response.status_code == 200
    assert '残業届　1件' in list_response.text
    assert f'/apply/hr/approved/overtime/{REQUEST_ID}' in list_response.text
    overtime_count_query = next(
        (query, params)
        for query, params in connection.queries
        if query.startswith('SELECT count(*) AS n FROM overtime_requests')
    )
    assert 'status=%s' in overtime_count_query[0]
    assert overtime_count_query[1] == ('APPROVED',)

    assert detail_response.status_code == 200
    assert '残業届　申請番号 832' in detail_response.text
    assert '時間外勤務の業務内容' in detail_response.text
    assert '&lt;script&gt;monthly close&lt;/script&gt;' in detail_response.text
    assert '時間外勤務の理由' in detail_response.text
