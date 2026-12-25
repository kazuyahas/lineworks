"""Mocked HTTP compatibility tests for approval screens and POST routes."""
import base64
import json
import os
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timezone
from html import unescape
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner

os.environ.setdefault('SESSION_SECRET', 'route-test-only-not-for-production')
SESSION_SECRET = os.environ['SESSION_SECRET']

from app.approval_html import render_decision_form
from app.main import app
from app.routers import application_approvals, commute_workflow, late_early_workflow


REQUEST_ID = 123
CSRF_VALUE = 'valid-csrf-token'


@dataclass(frozen=True)
class Endpoint:
    name: str
    module: object
    path: str
    csrf_field: str
    csrf_session_key: str
    redirect_to: str


ENDPOINTS = (
    Endpoint(
        'common_commute',
        application_approvals,
        f'/apply/approvals/commute/{REQUEST_ID}/decision',
        'csrf_token',
        'approval_csrf',
        '/apply/approvals',
    ),
    Endpoint(
        'common_late_early',
        application_approvals,
        f'/apply/approvals/late_early/{REQUEST_ID}/decision',
        'csrf_token',
        'approval_csrf',
        '/apply/approvals',
    ),
    Endpoint(
        'overtime',
        application_approvals,
        f'/apply/approvals/overtime/{REQUEST_ID}/decision',
        'csrf_token',
        'approval_csrf',
        '/apply/approvals',
    ),
    Endpoint(
        'commute',
        commute_workflow,
        f'/apply/commute/{REQUEST_ID}/decision',
        'csrf',
        'commute_csrf',
        '/apply/commute/approvals',
    ),
    Endpoint(
        'late_early',
        late_early_workflow,
        f'/apply/late-early/{REQUEST_ID}/decision',
        'csrf',
        'late_early_csrf',
        '/apply/late-early/approvals',
    ),
)


class FakeCursor:
    def __init__(self, row=None, rows=()):
        self.row = row
        self.rows = list(rows)

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(
        self,
        actor_id='approver',
        applicant_id='applicant',
        assigned_id='approver',
        admin=False,
        approver_record=True,
        approver_active=True,
        request_exists=True,
        status='PENDING',
        approval_rows=(),
        common_rows=(),
        common_total=None,
        commute_rows=(),
        active_approvers=None,
    ):
        self.actor_id = actor_id
        self.applicant_id = applicant_id
        self.assigned_id = assigned_id
        self.admin = admin
        self.approver_record = approver_record
        self.approver_active = approver_active
        self.request_exists = request_exists
        self.status = status
        self.approval_rows = list(approval_rows)
        self.common_rows = list(common_rows)
        self.common_total = (
            len(self.common_rows) if common_total is None else common_total
        )
        self.commute_rows = list(commute_rows)
        self.active_approvers = list(
            active_approvers
            if active_approvers is not None
            else [{'user_id': actor_id, 'display_name': '承認者'}]
        )
        self.queries = []
        self.update_queries = []
        self.update_attempts = 0
        self.successful_updates = 0
        self.history = []

    def execute(self, query, params=()):
        normalized = ' '.join(query.split())
        params = tuple(params)
        self.queries.append((normalized, params))

        if normalized.startswith(
            'SELECT user_id,display_name FROM workflow_approvers'
        ):
            return FakeCursor(rows=self.active_approvers)

        if 'FROM workflow_approvers' in normalized:
            exists = self.approver_record
            if 'is_active=TRUE' in normalized:
                exists = exists and self.approver_active
            return FakeCursor({'user_id': self.actor_id} if exists else None)

        if 'FROM workflow_admins' in normalized:
            return FakeCursor({'user_id': self.actor_id} if self.admin else None)

        if normalized.startswith('SELECT r.*,u.display_name applicant_name'):
            return FakeCursor(rows=self.approval_rows)

        if normalized.startswith('SELECT count(*) AS n FROM ('):
            return FakeCursor({'n': self.common_total})

        if normalized.startswith('SELECT * FROM ('):
            return FakeCursor(rows=self.common_rows)

        if normalized.startswith(
            'SELECT request_id,applicant_user_id,approver_user_id,status,'
            'residence,reason,total_amount FROM commute_requests'
        ):
            return FakeCursor(rows=self.commute_rows)

        if normalized.startswith('SELECT status FROM '):
            assigned = self.request_exists and self.assigned_id == self.actor_id
            return FakeCursor({'status': self.status} if assigned else None)

        if normalized.startswith('SELECT applicant_user_id FROM '):
            if not self.request_exists:
                return FakeCursor()
            return FakeCursor({'applicant_user_id': self.applicant_id})

        if normalized.startswith('SELECT approver_user_id,status FROM commute_requests'):
            if not self.request_exists:
                return FakeCursor()
            return FakeCursor((self.assigned_id, self.status))

        if normalized.startswith('SELECT 1 FROM late_early_requests'):
            eligible = (
                self.request_exists
                and self.assigned_id == self.actor_id
                and self.status == 'PENDING'
            )
            return FakeCursor({'eligible': 1} if eligible else None)

        if normalized.startswith('UPDATE '):
            self.update_queries.append((normalized, params))
            self.update_attempts += 1
            assigned = self.request_exists and self.assigned_id == self.actor_id
            is_undo = "SET status='PENDING'" in normalized
            eligible_status = (
                self.status == params[2] if is_undo else self.status == 'PENDING'
            )
            if assigned and eligible_status:
                self.status = 'PENDING' if is_undo else params[0]
                self.successful_updates += 1
                if 'RETURNING request_id' in normalized:
                    return FakeCursor({'request_id': REQUEST_ID})
            return FakeCursor()

        if normalized.startswith('INSERT INTO ') and '_history' in normalized:
            self.history.append((normalized, params))
            return FakeCursor()

        raise AssertionError(f'Unexpected mocked SQL: {normalized}')


@contextmanager
def fake_connection(connection):
    yield connection


@pytest.fixture
def client():
    test_client = TestClient(app, follow_redirects=False)
    yield test_client
    test_client.close()


def session_headers(user_id, csrf_key, csrf_value=CSRF_VALUE):
    session = {'user_id': user_id, csrf_key: csrf_value}
    payload = base64.b64encode(json.dumps(session).encode('utf-8'))
    cookie = TimestampSigner(SESSION_SECRET).sign(payload).decode('ascii')
    return {'cookie': f'lw_session={cookie}'}


def post_decision(
    client,
    monkeypatch,
    endpoint,
    connection,
    actor_id='approver',
    decision='APPROVED',
    csrf_value=CSRF_VALUE,
):
    monkeypatch.setattr(
        endpoint.module,
        'db',
        lambda: fake_connection(connection),
    )
    return client.post(
        endpoint.path,
        data={
            endpoint.csrf_field: csrf_value,
            'decision': decision,
            'comment': 'test comment',
        },
        headers=session_headers(actor_id, endpoint.csrf_session_key),
    )


def late_early_approval_row(
    applicant_id='applicant',
    assigned_id='approver',
):
    return {
        'request_id': REQUEST_ID,
        'request_type': 'late',
        'applicant_user_id': applicant_id,
        'applicant_name': '申請者',
        'approver_user_id': assigned_id,
        'approver_name': '承認者',
        'target_date': '2026-12-22',
        'scheduled_time': '09:00',
        'actual_time': '09:30',
        'reason': 'test',
    }


def common_approval_row(
    status='PENDING',
    applicant_id='applicant',
    assigned_id='approver',
    kind='commute',
):
    subtype = {'late_early': 'late', 'leave': 'paid'}.get(kind)
    return {
        'kind': kind,
        'request_id': REQUEST_ID,
        'applied_at': datetime(2026, 12, 22, 12, tzinfo=timezone.utc),
        'status': status,
        'approval_deadline': '2026-12-31',
        'decision_comment': '確認コメント',
        'applicant_user_id': applicant_id,
        'approver_user_id': assigned_id,
        'applicant_name': '申請者',
        'approver_name': '承認者',
        'target_date': '2026-12-22',
        'subtype': subtype,
        'details': '申請内容',
    }


def commute_approval_row(
    request_id=REQUEST_ID,
    status='PENDING',
    applicant_id='applicant',
    assigned_id='approver',
):
    return (
        request_id,
        applicant_id,
        assigned_id,
        status,
        '住所',
        '変更理由',
        12000,
    )


def get_common_approvals(
    client, monkeypatch, connection, actor_id='approver', params=None
):
    monkeypatch.setattr(
        application_approvals,
        'db',
        lambda: fake_connection(connection),
    )
    return client.get(
        '/apply/approvals',
        params=params,
        headers=session_headers(actor_id, 'approval_csrf'),
    )


def get_commute_approvals(client, monkeypatch, connection, actor_id='approver'):
    monkeypatch.setattr(
        commute_workflow,
        'db',
        lambda: fake_connection(connection),
    )
    return client.get(
        '/apply/commute/approvals',
        headers=session_headers(actor_id, 'commute_csrf'),
    )


def get_late_early_approvals(client, monkeypatch, connection, actor_id):
    monkeypatch.setattr(
        late_early_workflow,
        'db',
        lambda: fake_connection(connection),
    )
    return client.get(
        '/apply/late-early/approvals',
        headers=session_headers(actor_id, 'late_early_csrf'),
    )


def post_common_undo(
    client,
    monkeypatch,
    connection,
    actor_id='approver',
    csrf_value=CSRF_VALUE,
):
    monkeypatch.setattr(
        application_approvals,
        'db',
        lambda: fake_connection(connection),
    )
    return client.post(
        f'/apply/approvals/commute/{REQUEST_ID}/undo',
        data={'csrf_token': csrf_value},
        headers=session_headers(actor_id, 'approval_csrf'),
    )


@pytest.mark.parametrize('endpoint', ENDPOINTS, ids=lambda item: item.name)
@pytest.mark.parametrize('decision', ['APPROVED', 'REJECTED'])
def test_approval_and_rejection_succeed(endpoint, decision, client, monkeypatch):
    connection = FakeConnection()

    response = post_decision(client, monkeypatch, endpoint, connection, decision=decision)

    assert response.status_code == 303
    assert response.headers['location'] == endpoint.redirect_to
    assert connection.status == decision
    assert connection.successful_updates == 1
    assert len(connection.history) == 1
    assert connection.history[0][1] == (
        REQUEST_ID,
        'approver',
        decision,
        'PENDING',
        decision,
    )


@pytest.mark.parametrize(
    ('endpoint_name', 'expected_status'),
    [
        ('common_commute', 409),
        ('common_late_early', 409),
        ('overtime', 409),
        ('commute', 403),
        ('late_early', 409),
    ],
)
def test_unassigned_user_is_rejected(
    endpoint_name, expected_status, client, monkeypatch
):
    endpoint = next(item for item in ENDPOINTS if item.name == endpoint_name)
    connection = FakeConnection(actor_id='other-approver')

    response = post_decision(
        client,
        monkeypatch,
        endpoint,
        connection,
        actor_id='other-approver',
    )

    assert response.status_code == expected_status
    assert connection.history == []
    assert connection.successful_updates == 0


@pytest.mark.parametrize(
    'endpoint',
    ENDPOINTS,
    ids=lambda item: item.name,
)
def test_non_admin_cannot_approve_self(endpoint, client, monkeypatch):
    connection = FakeConnection(
        actor_id='applicant',
        applicant_id='applicant',
        assigned_id='applicant',
        admin=False,
    )

    response = post_decision(
        client,
        monkeypatch,
        endpoint,
        connection,
        actor_id='applicant',
    )

    assert response.status_code == 403
    assert connection.update_attempts == 0
    assert connection.history == []


@pytest.mark.parametrize(
    'endpoint',
    [endpoint for endpoint in ENDPOINTS if endpoint.name != 'overtime'],
    ids=lambda item: item.name,
)
def test_admin_can_approve_self(endpoint, client, monkeypatch):
    connection = FakeConnection(
        actor_id='applicant',
        applicant_id='applicant',
        assigned_id='applicant',
        admin=True,
    )

    response = post_decision(
        client,
        monkeypatch,
        endpoint,
        connection,
        actor_id='applicant',
    )

    assert response.status_code == 303
    assert connection.status == 'APPROVED'
    assert any('FROM workflow_admins' in query for query, _ in connection.queries)
    assert len(connection.history) == 1


def test_overtime_admin_can_approve_own_request(client, monkeypatch):
    endpoint = next(item for item in ENDPOINTS if item.name == 'overtime')
    connection = FakeConnection(
        actor_id='applicant',
        applicant_id='applicant',
        assigned_id='applicant',
        admin=True,
    )

    response = post_decision(
        client, monkeypatch, endpoint, connection, actor_id='applicant'
    )

    assert response.status_code == 303
    assert response.headers['location'] == '/apply/approvals'
    assert connection.status == 'APPROVED'
    assert connection.successful_updates == 1
    assert len(connection.history) == 1


def test_overtime_appears_in_assigned_approver_list(client, monkeypatch):
    row = common_approval_row(kind='overtime')
    connection = FakeConnection(common_rows=[row])

    response = get_common_approvals(
        client, monkeypatch, connection, params={'kind': 'overtime'}
    )

    assert response.status_code == 200
    assert '残業届 No.123' in response.text
    assert 'action="/apply/approvals/overtime/123/decision"' in response.text
    overtime_query, params = next(
        (query, params)
        for query, params in connection.queries
        if 'FROM overtime_requests r' in query
    )
    assert 'r.approver_user_id=%s' in overtime_query
    assert params[:2] == ('approver', 'PENDING')


def test_overtime_list_requires_active_approver(client, monkeypatch):
    connection = FakeConnection(
        approver_record=False,
        approver_active=False,
    )

    response = get_common_approvals(
        client, monkeypatch, connection, params={'kind': 'overtime'}
    )

    assert response.status_code == 403
    assert not any(
        'FROM overtime_requests r' in query
        for query, _ in connection.queries
    )


def test_overtime_admin_sees_own_request_with_action_buttons(
    client, monkeypatch
):
    row = common_approval_row(
        applicant_id='applicant',
        assigned_id='applicant',
        kind='overtime',
    )
    connection = FakeConnection(
        actor_id='applicant',
        applicant_id='applicant',
        assigned_id='applicant',
        admin=True,
        common_rows=[row],
    )

    response = get_common_approvals(
        client,
        monkeypatch,
        connection,
        actor_id='applicant',
        params={'kind': 'overtime'},
    )

    assert response.status_code == 200
    assert 'action="/apply/approvals/overtime/123/decision"' in response.text
    assert 'name="decision"' in response.text


@pytest.mark.parametrize(
    ('endpoint', 'status'),
    [
        (endpoint, status)
        for endpoint in ENDPOINTS
        for status in ('APPROVED', 'REJECTED', 'WITHDRAWN')
    ],
    ids=lambda item: item.name if isinstance(item, Endpoint) else item,
)
def test_non_pending_request_cannot_be_decided(endpoint, status, client, monkeypatch):
    connection = FakeConnection(status=status)

    response = post_decision(client, monkeypatch, endpoint, connection)

    assert response.status_code == 409
    assert connection.status == status
    assert connection.history == []


@pytest.mark.parametrize(
    ('endpoint_name', 'expected_status'),
    [
        ('common_commute', 404),
        ('common_late_early', 404),
        ('overtime', 404),
        ('commute', 404),
        ('late_early', 409),
    ],
)
def test_missing_request_keeps_endpoint_error_code(
    endpoint_name, expected_status, client, monkeypatch
):
    endpoint = next(item for item in ENDPOINTS if item.name == endpoint_name)
    connection = FakeConnection(request_exists=False)

    response = post_decision(client, monkeypatch, endpoint, connection)

    assert response.status_code == expected_status
    assert connection.successful_updates == 0
    assert connection.history == []


@pytest.mark.parametrize(
    'endpoint',
    ENDPOINTS,
    ids=lambda item: item.name,
)
def test_invalid_csrf_is_forbidden_before_database_access(
    endpoint, client, monkeypatch
):
    connection = FakeConnection()

    response = post_decision(
        client,
        monkeypatch,
        endpoint,
        connection,
        csrf_value='invalid-csrf-token',
    )

    assert response.status_code == 403
    assert connection.queries == []


@pytest.mark.parametrize(
    'endpoint',
    ENDPOINTS,
    ids=lambda item: item.name,
)
def test_sql_update_conditions_and_locking_are_preserved(
    endpoint, client, monkeypatch
):
    connection = FakeConnection()
    response = post_decision(client, monkeypatch, endpoint, connection)
    assert response.status_code == 303

    statements = [query for query, _ in connection.queries]
    updates = [query for query, _ in connection.update_queries]
    has_for_update = any('FOR UPDATE' in query.upper() for query in statements)

    if endpoint.name.startswith('common'):
        assert not has_for_update
        assert len(updates) == 1
        assert (
            "WHERE request_id=%s AND approver_user_id=%s AND status='PENDING' "
            'RETURNING request_id'
        ) in updates[0]
    elif endpoint.name == 'commute':
        assert has_for_update
        assert any(
            'SELECT approver_user_id,status FROM commute_requests '
            'WHERE request_id=%s FOR UPDATE' in query
            for query in statements
        )
        assert len(updates) == 1
    elif endpoint.name == 'late_early':
        assert not has_for_update
        assert any(
            "FROM late_early_requests WHERE request_id=%s "
            "AND approver_user_id=%s AND status='PENDING'"
            in query
            for query in statements
        )
        assert (
            "WHERE request_id=%s AND approver_user_id=%s AND status='PENDING' "
            'RETURNING request_id'
        ) in updates[0]
    else:
        assert not has_for_update
        assert any(
            'SELECT applicant_user_id FROM overtime_requests '
            'WHERE request_id=%s' in query
            for query in statements
        )
        assert (
            "WHERE request_id=%s AND approver_user_id=%s AND status='PENDING' "
            'RETURNING request_id'
        ) in updates[0]


@pytest.mark.parametrize(
    'endpoint',
    ENDPOINTS,
    ids=lambda item: item.name,
)
def test_repeated_decision_does_not_duplicate_history(
    endpoint, client, monkeypatch
):
    connection = FakeConnection()

    first = post_decision(client, monkeypatch, endpoint, connection, decision='APPROVED')
    second = post_decision(client, monkeypatch, endpoint, connection, decision='REJECTED')

    assert first.status_code == 303
    assert second.status_code == 409
    assert connection.status == 'APPROVED'
    assert connection.successful_updates == 1
    assert len(connection.history) == 1


@pytest.mark.parametrize(
    ('approver_record', 'approver_active'),
    [(True, False), (False, False)],
    ids=['inactive', 'missing'],
)
def test_late_early_approval_list_requires_active_approver(
    approver_record, approver_active, client, monkeypatch
):
    connection = FakeConnection(
        approver_record=approver_record,
        approver_active=approver_active,
    )

    response = get_late_early_approvals(
        client,
        monkeypatch,
        connection,
        actor_id='approver',
    )

    assert response.status_code == 403
    assert not any(
        query.startswith('SELECT r.*,u.display_name applicant_name')
        for query, _ in connection.queries
    )


@pytest.mark.parametrize(
    ('approver_record', 'approver_active'),
    [(True, False), (False, False)],
    ids=['inactive', 'missing'],
)
def test_late_early_decision_requires_active_approver(
    approver_record, approver_active, client, monkeypatch
):
    endpoint = next(item for item in ENDPOINTS if item.name == 'late_early')
    connection = FakeConnection(
        approver_record=approver_record,
        approver_active=approver_active,
    )

    response = post_decision(client, monkeypatch, endpoint, connection)

    assert response.status_code == 403
    assert not any(
        'FROM late_early_requests' in query for query, _ in connection.queries
    )
    assert connection.update_attempts == 0
    assert connection.history == []


def test_late_early_non_admin_self_has_no_decision_buttons(client, monkeypatch):
    connection = FakeConnection(
        actor_id='applicant',
        applicant_id='applicant',
        assigned_id='applicant',
        approval_rows=[late_early_approval_row('applicant', 'applicant')],
    )

    response = get_late_early_approvals(
        client,
        monkeypatch,
        connection,
        actor_id='applicant',
    )

    assert response.status_code == 200
    assert f'action="/apply/late-early/{REQUEST_ID}/decision"' not in response.text


def test_late_early_admin_self_has_decision_buttons_and_can_approve(
    client, monkeypatch
):
    connection = FakeConnection(
        actor_id='applicant',
        applicant_id='applicant',
        assigned_id='applicant',
        admin=True,
        approval_rows=[late_early_approval_row('applicant', 'applicant')],
    )

    response = get_late_early_approvals(
        client,
        monkeypatch,
        connection,
        actor_id='applicant',
    )

    assert response.status_code == 200
    assert f'action="/apply/late-early/{REQUEST_ID}/decision"' in response.text

    decision_response = post_decision(
        client,
        monkeypatch,
        next(item for item in ENDPOINTS if item.name == 'late_early'),
        connection,
        actor_id='applicant',
    )

    assert decision_response.status_code == 303
    assert connection.status == 'APPROVED'
    assert len(connection.history) == 1


def test_late_early_admin_has_no_buttons_for_unassigned_request(
    client, monkeypatch
):
    connection = FakeConnection(
        actor_id='admin',
        applicant_id='applicant',
        assigned_id='other-approver',
        admin=True,
        approval_rows=[late_early_approval_row('applicant', 'other-approver')],
    )

    response = get_late_early_approvals(
        client,
        monkeypatch,
        connection,
        actor_id='admin',
    )

    assert response.status_code == 200
    assert f'action="/apply/late-early/{REQUEST_ID}/decision"' not in response.text


@pytest.mark.parametrize('period,months', [('3m', 3), ('1y', 12), ('all', None)])
def test_common_approval_period_condition(period, months, client, monkeypatch):
    connection = FakeConnection(common_rows=[common_approval_row()])
    today_before = datetime.now(ZoneInfo('Asia/Tokyo')).date()

    response = get_common_approvals(
        client,
        monkeypatch,
        connection,
        params={'period': period, 'kind': 'commute'},
    )

    assert response.status_code == 200
    count_query, params = next(
        (query, values)
        for query, values in connection.queries
        if query.startswith('SELECT count(*) AS n FROM (')
    )
    if months is None:
        assert 'r.applied_at >= %s' not in count_query
        assert len(params) == 1
    else:
        assert 'r.applied_at >= %s' in count_query
        since = next(value for value in params if isinstance(value, date))
        today_after = datetime.now(ZoneInfo('Asia/Tokyo')).date()
        expected = {
            application_approvals.months_ago(today_before, months),
            application_approvals.months_ago(today_after, months),
        }
        assert since in expected


def test_common_approval_combined_search_conditions(client, monkeypatch):
    connection = FakeConnection(
        common_rows=[common_approval_row(status='REJECTED', kind='leave')]
    )

    response = get_common_approvals(
        client,
        monkeypatch,
        connection,
        params={
            'status': 'REJECTED',
            'period': 'all',
            'kind': 'leave',
            'leave_type': 'paid',
            'approver': 'approver',
        },
    )

    assert response.status_code == 200
    query, params = next(
        (query, values)
        for query, values in connection.queries
        if query.startswith('SELECT count(*) AS n FROM (')
    )
    assert "'leave'::text AS kind" in query
    assert 'r.approver_user_id=%s' in query
    assert 'r.status=%s' in query
    assert 'r.leave_type=%s' in query
    assert 'r.applied_at >= %s' not in query
    assert params == ('approver', 'REJECTED', 'paid')
    assert '<option value="REJECTED" selected>' in response.text
    assert '<option value="leave" selected>' in response.text
    assert '<option value="paid" selected>' in response.text


def test_common_approval_pagination_preserves_filters(client, monkeypatch):
    connection = FakeConnection(
        common_rows=[common_approval_row(kind='late_early')],
        common_total=45,
    )

    response = get_common_approvals(
        client,
        monkeypatch,
        connection,
        params={
            'status': 'all',
            'period': '1y',
            'kind': 'late_early',
            'leave_type': 'all',
            'approver': 'all',
            'page': 2,
        },
    )

    assert response.status_code == 200
    html = unescape(response.text)
    assert (
        '/apply/approvals?status=all&period=1y&kind=late_early&leave_type=all'
        '&approver=all&page=1'
    ) in html
    assert (
        '/apply/approvals?status=all&period=1y&kind=late_early&leave_type=all'
        '&approver=all&page=3'
    ) in html
    query, params = next(
        (query, values)
        for query, values in connection.queries
        if query.startswith('SELECT * FROM (')
    )
    assert 'ORDER BY applied_at DESC,kind,request_id DESC LIMIT %s OFFSET %s' in query
    assert params[-2:] == (20, 20)


def test_commute_approval_list_conditions_and_limit(client, monkeypatch):
    connection = FakeConnection(
        commute_rows=[
            commute_approval_row(status='PENDING'),
            commute_approval_row(request_id=124, status='APPROVED'),
        ]
    )

    response = get_commute_approvals(client, monkeypatch, connection)

    assert response.status_code == 200
    query = next(
        query
        for query, _ in connection.queries
        if query.startswith('SELECT request_id,applicant_user_id,approver_user_id,status')
    )
    assert 'FROM commute_requests ORDER BY applied_at DESC LIMIT 200' in query
    assert ' WHERE ' not in query
    assert 'name="decision" value="APPROVED"' in response.text
    assert 'name="decision" value="REJECTED"' in response.text
    assert response.text.count('action="/apply/commute/123/decision"') == 1


def test_late_early_approval_list_conditions_and_limit(client, monkeypatch):
    connection = FakeConnection(
        approval_rows=[late_early_approval_row()],
    )

    response = get_late_early_approvals(
        client,
        monkeypatch,
        connection,
        actor_id='approver',
    )

    assert response.status_code == 200
    query = next(
        query
        for query, _ in connection.queries
        if query.startswith('SELECT r.*,u.display_name applicant_name')
    )
    assert "WHERE r.status='PENDING' ORDER BY r.applied_at DESC LIMIT 100" in query


@pytest.mark.parametrize(
    ('screen', 'expected_action', 'csrf_field'),
    [
        (
            'common',
            f'/apply/approvals/commute/{REQUEST_ID}/decision',
            'csrf_token',
        ),
        ('commute', f'/apply/commute/{REQUEST_ID}/decision', 'csrf'),
        (
            'late_early',
            f'/apply/late-early/{REQUEST_ID}/decision',
            'csrf',
        ),
    ],
)
def test_approval_screens_render_decision_forms_and_csrf(
    screen, expected_action, csrf_field, client, monkeypatch
):
    connection = FakeConnection()
    if screen == 'common':
        connection.common_rows = [common_approval_row()]
        response = get_common_approvals(client, monkeypatch, connection)
    elif screen == 'commute':
        connection.commute_rows = [commute_approval_row()]
        response = get_commute_approvals(client, monkeypatch, connection)
    else:
        connection.approval_rows = [late_early_approval_row()]
        response = get_late_early_approvals(
            client,
            monkeypatch,
            connection,
            actor_id='approver',
        )

    assert response.status_code == 200
    assert f'action="{expected_action}"' in response.text
    assert f'name="{csrf_field}" value="{CSRF_VALUE}"' in response.text
    assert 'name="decision" value="APPROVED"' in response.text
    assert 'name="decision" value="REJECTED"' in response.text


@pytest.mark.parametrize(
    ('screen', 'admin', 'shows_form'),
    [
        ('common', False, False),
        ('common', True, True),
        ('commute', False, False),
        ('commute', True, True),
    ],
)
def test_common_and_commute_self_approval_button_visibility(
    screen, admin, shows_form, client, monkeypatch
):
    actor_id = 'applicant'
    connection = FakeConnection(
        actor_id=actor_id,
        applicant_id=actor_id,
        assigned_id=actor_id,
        admin=admin,
    )
    if screen == 'common':
        connection.common_rows = [
            common_approval_row(
                applicant_id=actor_id,
                assigned_id=actor_id,
            )
        ]
        response = get_common_approvals(
            client,
            monkeypatch,
            connection,
            actor_id=actor_id,
        )
        action = f'/apply/approvals/commute/{REQUEST_ID}/decision'
    else:
        connection.commute_rows = [
            commute_approval_row(
                applicant_id=actor_id,
                assigned_id=actor_id,
            )
        ]
        response = get_commute_approvals(
            client,
            monkeypatch,
            connection,
            actor_id=actor_id,
        )
        action = f'/apply/commute/{REQUEST_ID}/decision'

    assert response.status_code == 200
    assert (f'action="{action}"' in response.text) is shows_form


@pytest.mark.parametrize(
    ('status', 'label'),
    [('APPROVED', '承認済み'), ('REJECTED', '却下')],
)
def test_common_approval_undo_button_visibility(
    status, label, client, monkeypatch
):
    connection = FakeConnection(
        status=status,
        common_rows=[common_approval_row(status=status)],
    )

    response = get_common_approvals(client, monkeypatch, connection)

    assert response.status_code == 200
    assert f'action="/apply/approvals/commute/{REQUEST_ID}/undo"' in response.text
    assert f'{label}を取り消す' in response.text
    assert f'action="/apply/approvals/commute/{REQUEST_ID}/decision"' not in response.text


@pytest.mark.parametrize('status', ['APPROVED', 'REJECTED'])
def test_common_approval_undo_succeeds(status, client, monkeypatch):
    connection = FakeConnection(status=status)

    response = post_common_undo(client, monkeypatch, connection)

    assert response.status_code == 303
    assert response.headers['location'] == '/apply/approvals'
    assert connection.status == 'PENDING'
    assert connection.successful_updates == 1
    assert len(connection.history) == 1
    assert connection.history[0][1] == (
        REQUEST_ID,
        'approver',
        f'UNDO_{status}',
        status,
        'PENDING',
    )


@pytest.mark.parametrize(
    ('status', 'actor_id'),
    [('PENDING', 'approver'), ('APPROVED', 'other-approver')],
)
def test_common_approval_undo_rejected_with_409(
    status, actor_id, client, monkeypatch
):
    connection = FakeConnection(
        actor_id=actor_id,
        status=status,
    )

    response = post_common_undo(
        client,
        monkeypatch,
        connection,
        actor_id=actor_id,
    )

    assert response.status_code == 409
    assert connection.update_attempts == 0
    assert connection.history == []


def test_common_approval_undo_invalid_csrf_is_forbidden(client, monkeypatch):
    connection = FakeConnection(status='APPROVED')

    response = post_common_undo(
        client,
        monkeypatch,
        connection,
        csrf_value='invalid-csrf-token',
    )

    assert response.status_code == 403
    assert connection.queries == []


@pytest.mark.parametrize(
    ('options', 'expected'),
    [
        (
            {
                'action': (
                    '/apply/approvals/commute/123/decision?source=unit&mode=test'
                ),
                'csrf_field': 'csrf_token',
                'csrf_value': 'token&"<',
                'comment_label': 'コメント',
                'comment_maxlength': 2000,
                'actions_class': 'actions',
                'approve_button_class': 'btn primary',
                'reject_button_class': 'btn secondary',
                'confirm': True,
            },
            '<form method="post" action="/apply/approvals/commute/123/decision'
            '?source=unit&amp;mode=test" onsubmit="return confirm(\'確定しますか？\')">'
            '<input type="hidden" name="csrf_token" value="token&amp;&quot;&lt;">'
            '<label>コメント<textarea name="comment" maxlength="2000"></textarea>'
            '</label><div class="actions"><button class="btn primary" '
            'name="decision" value="APPROVED">承認</button><button '
            'class="btn secondary" name="decision" value="REJECTED">却下</button>'
            '</div></form>',
        ),
        (
            {
                'action': '/apply/commute/123/decision',
                'csrf_field': 'csrf',
                'csrf_value': CSRF_VALUE,
                'comment_label': 'コメント',
                'comment_maxlength': None,
            },
            '<form method="post" action="/apply/commute/123/decision">'
            '<input type="hidden" name="csrf" value="valid-csrf-token">'
            '<label>コメント<textarea name="comment"></textarea></label>'
            '<button name="decision" value="APPROVED">承認</button>'
            '<button name="decision" value="REJECTED">却下</button></form>',
        ),
        (
            {
                'action': '/apply/late-early/123/decision',
                'csrf_field': 'csrf',
                'csrf_value': CSRF_VALUE,
                'comment_label': '承認・却下コメント',
                'comment_maxlength': 1000,
                'form_class': 'late-form',
                'actions_class': 'actions',
                'approve_button_class': 'btn primary',
                'reject_button_class': 'btn secondary',
            },
            '<form class="late-form" method="post" '
            'action="/apply/late-early/123/decision">'
            '<input type="hidden" name="csrf" value="valid-csrf-token">'
            '<label>承認・却下コメント<textarea name="comment" maxlength="1000">'
            '</textarea></label><div class="actions"><button class="btn primary" '
            'name="decision" value="APPROVED">承認</button><button '
            'class="btn secondary" name="decision" value="REJECTED">却下</button>'
            '</div></form>',
        ),
    ],
    ids=['common', 'commute', 'late-early'],
)
def test_decision_form_renderer_preserves_existing_html(options, expected):
    assert render_decision_form(**options) == expected
