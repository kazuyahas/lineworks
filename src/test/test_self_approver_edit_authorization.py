"""Self-approver authorization tests for bank and holiday-work edit POSTs."""
import base64
import json
import os
from contextlib import contextmanager
from datetime import date

import pytest
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner

os.environ.setdefault('SESSION_SECRET', 'route-test-only-not-for-production')
SESSION_SECRET = os.environ['SESSION_SECRET']

from app.routers import bank_edit, holidaywork_workflow


REQUEST_ID = 123
CSRF_VALUE = 'valid-csrf-token'


class FakeCursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class FakeCipher:
    def encrypt(self, value):
        return b'encrypted-account'


class FakeConnection:
    def __init__(
        self,
        *,
        actor_id='applicant',
        admin=False,
        owner_id='applicant',
        status='PENDING',
        request_exists=True,
        approver_ids=None,
    ):
        self.actor_id = actor_id
        self.admin = admin
        self.owner_id = owner_id
        self.status = status
        self.request_exists = request_exists
        self.approver_ids = set(approver_ids or {'applicant', 'approver'})
        self.queries = []
        self.updates = []
        self.history = []

    def execute(self, query, params=()):
        normalized = ' '.join(query.split())
        params = tuple(params)
        self.queries.append((normalized, params))

        if normalized.startswith('SELECT approver_user_id,approval_deadline'):
            request_id, applicant_id = params
            if (
                self.request_exists
                and request_id == REQUEST_ID
                and applicant_id == self.owner_id
            ):
                return FakeCursor(
                    (
                        'approver',
                        date(2027, 1, 1),
                        date(2027, 1, 2),
                        'change',
                        'salary',
                        'encrypted-account',
                        '1234',
                        self.status,
                    )
                )
            return FakeCursor()

        if normalized.startswith(
            'SELECT request_id FROM holidaywork_requests '
            'WHERE request_id=%s AND applicant_user_id=%s AND status='
        ):
            request_id, applicant_id = params
            if (
                self.request_exists
                and request_id == REQUEST_ID
                and applicant_id == self.owner_id
                and self.status == 'PENDING'
            ):
                return FakeCursor({'request_id': REQUEST_ID})
            return FakeCursor()

        if 'FROM workflow_admins' in normalized:
            return FakeCursor({'user_id': self.actor_id} if self.admin else None)

        if 'FROM workflow_approvers' in normalized:
            approver_id = params[0]
            return FakeCursor(
                {'user_id': approver_id}
                if approver_id in self.approver_ids
                else None
            )

        if normalized.startswith('UPDATE bank_requests'):
            self.updates.append((normalized, params))
            return FakeCursor()

        if normalized.startswith('UPDATE holidaywork_requests'):
            self.updates.append((normalized, params))
            return FakeCursor({'request_id': REQUEST_ID})

        if normalized.startswith('INSERT INTO ') and '_history' in normalized:
            self.history.append((normalized, params))
            return FakeCursor()

        raise AssertionError(f'Unexpected mocked SQL: {normalized}')


@contextmanager
def fake_connection(connection):
    yield connection


def session_headers(user_id, csrf_key):
    payload = base64.b64encode(
        json.dumps({'user_id': user_id, csrf_key: CSRF_VALUE}).encode('utf-8')
    )
    cookie = TimestampSigner(SESSION_SECRET).sign(payload).decode('ascii')
    return {'cookie': f'lw_session={cookie}'}


def bank_form(approver_id):
    return {
        'csrf': CSRF_VALUE,
        'approver_user_id': approver_id,
        'change_reason': 'change',
        'transfer_target': 'salary',
        'account_type': 'ordinary',
        'approval_deadline': '2027-01-01',
        'effective_date': '2027-01-02',
        'bank_code': '1234',
        'bank_name': 'Test Bank',
        'branch_code': '123',
        'branch_name': 'Test Branch',
        'account_number': '',
        'account_holder_kana': 'テスト',
    }


def holidaywork_form(approver_id):
    return {
        'csrf_token': CSRF_VALUE,
        'approver_id': approver_id,
        'approval_deadline': '2027-01-01',
        'holiday_work_date': '2027-01-02',
        'start_time': '09:00',
        'end_time': '17:00',
        'break_minutes': '60',
        'substitute_holiday': '',
        'holiday_work_detail': 'Test work',
        'holiday_work_reason': 'Test reason',
    }


@pytest.fixture
def app_client():
    from app.main import app

    test_client = TestClient(app, follow_redirects=False)
    yield test_client
    test_client.close()


def post_edit(app_client, monkeypatch, endpoint, connection, user_id, approver_id):
    monkeypatch.setattr(
        endpoint['db_owner'],
        endpoint['db_attr'],
        lambda: fake_connection(connection),
    )
    if endpoint['name'] == 'bank':
        monkeypatch.setattr(bank_edit, 'decrypt', lambda _: {'account_number': '1234567'})
        monkeypatch.setattr(bank_edit.common, 'key', lambda: FakeCipher())
    return app_client.post(
        endpoint['path'],
        data=endpoint['form'](approver_id),
        headers=session_headers(user_id, endpoint['csrf_key']),
    )


ENDPOINTS = (
    {
        'name': 'bank',
        'db_owner': bank_edit.common,
        'db_attr': 'db',
        'path': f'/apply/bank/{REQUEST_ID}/edit',
        'csrf_key': 'bank_csrf',
        'form': bank_form,
        'success_location': '/apply/my?kind=bank',
    },
    {
        'name': 'holidaywork',
        'db_owner': holidaywork_workflow,
        'db_attr': 'db',
        'path': f'/apply/holidaywork/{REQUEST_ID}/edit',
        'csrf_key': 'holidaywork_csrf',
        'form': holidaywork_form,
        'success_location': f'/apply/holidaywork/complete/{REQUEST_ID}',
    },
)


@pytest.mark.parametrize('endpoint', ENDPOINTS, ids=lambda item: item['name'])
def test_non_admin_cannot_assign_self(endpoint, app_client, monkeypatch):
    connection = FakeConnection()

    response = post_edit(
        app_client, monkeypatch, endpoint, connection, 'applicant', 'applicant'
    )

    assert response.status_code == 403
    assert connection.updates == []
    assert connection.history == []
    owner_check = next(
        query for query, _ in connection.queries
        if 'FROM bank_requests' in query or 'FROM holidaywork_requests' in query
    )
    assert "applicant_user_id=%s" in owner_check
    assert 'FOR UPDATE' in owner_check
    if endpoint['name'] == 'holidaywork':
        assert "status='PENDING'" in owner_check
    admin_check_index = next(
        index for index, (query, _) in enumerate(connection.queries)
        if 'FROM workflow_admins' in query
    )
    owner_check_index = next(
        index for index, (query, _) in enumerate(connection.queries)
        if query == owner_check
    )
    assert owner_check_index < admin_check_index


@pytest.mark.parametrize('endpoint', ENDPOINTS, ids=lambda item: item['name'])
def test_admin_can_assign_self(endpoint, app_client, monkeypatch):
    connection = FakeConnection(admin=True)

    response = post_edit(
        app_client, monkeypatch, endpoint, connection, 'applicant', 'applicant'
    )

    assert response.status_code == 303
    assert response.headers['location'] == endpoint['success_location']
    assert len(connection.updates) == 1
    assert len(connection.history) == 1
    assert any('FROM workflow_admins' in query for query, _ in connection.queries)


@pytest.mark.parametrize('endpoint', ENDPOINTS, ids=lambda item: item['name'])
def test_normal_edit_succeeds(endpoint, app_client, monkeypatch):
    connection = FakeConnection()

    response = post_edit(
        app_client, monkeypatch, endpoint, connection, 'applicant', 'approver'
    )

    assert response.status_code == 303
    assert len(connection.updates) == 1
    assert len(connection.history) == 1


@pytest.mark.parametrize(
    ('endpoint', 'expected_status'),
    [
        (ENDPOINTS[0], 404),
        (ENDPOINTS[1], 409),
    ],
    ids=['bank', 'holidaywork'],
)
def test_other_users_request_is_not_editable(
    endpoint, expected_status, app_client, monkeypatch
):
    connection = FakeConnection(owner_id='someone-else', admin=True)

    response = post_edit(
        app_client, monkeypatch, endpoint, connection, 'applicant', 'applicant'
    )

    assert response.status_code == expected_status
    assert connection.updates == []
    assert connection.history == []
    assert not any('FROM workflow_admins' in query for query, _ in connection.queries)


@pytest.mark.parametrize('endpoint', ENDPOINTS, ids=lambda item: item['name'])
def test_non_pending_request_is_not_editable(endpoint, app_client, monkeypatch):
    connection = FakeConnection(status='APPROVED')
    expected_status = 409

    response = post_edit(
        app_client, monkeypatch, endpoint, connection, 'applicant', 'applicant'
    )

    assert response.status_code == expected_status
    assert connection.updates == []
    assert connection.history == []
    assert not any('FROM workflow_admins' in query for query, _ in connection.queries)


@pytest.mark.parametrize(
    ('endpoint', 'expected_status'),
    [
        (ENDPOINTS[0], 404),
        (ENDPOINTS[1], 409),
    ],
    ids=['bank', 'holidaywork'],
)
def test_missing_request_is_not_editable(
    endpoint, expected_status, app_client, monkeypatch
):
    connection = FakeConnection(request_exists=False)

    response = post_edit(
        app_client, monkeypatch, endpoint, connection, 'applicant', 'applicant'
    )

    assert response.status_code == expected_status
    assert connection.updates == []
    assert connection.history == []
