"""Mocked HTTP compatibility tests for approval POST routes."""
import base64
import json
import os
from contextlib import contextmanager
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner

os.environ.setdefault('SESSION_SECRET', 'route-test-only-not-for-production')
SESSION_SECRET = os.environ['SESSION_SECRET']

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
        self.queries = []
        self.update_queries = []
        self.update_attempts = 0
        self.successful_updates = 0
        self.history = []

    def execute(self, query, params=()):
        normalized = ' '.join(query.split())
        params = tuple(params)
        self.queries.append((normalized, params))

        if 'FROM workflow_approvers' in normalized:
            exists = self.approver_record
            if 'is_active=TRUE' in normalized:
                exists = exists and self.approver_active
            return FakeCursor({'user_id': self.actor_id} if exists else None)

        if 'FROM workflow_admins' in normalized:
            return FakeCursor({'user_id': self.actor_id} if self.admin else None)

        if normalized.startswith('SELECT r.*,u.display_name applicant_name'):
            return FakeCursor(rows=self.approval_rows)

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
            pending = self.status == 'PENDING'
            if assigned and pending:
                self.status = params[0]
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


@pytest.mark.parametrize('endpoint', ENDPOINTS, ids=lambda item: item.name)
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
    else:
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
