"""残業届の新規申請・完了画面のテスト。"""
import base64
import json
import os
from datetime import date, time

import psycopg
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner

os.environ.setdefault('SESSION_SECRET', 'route-test-only-not-for-production')
SESSION_SECRET = os.environ['SESSION_SECRET']

from app.main import app  # noqa: E402
from app.routers import overtime_workflow  # noqa: E402


REQUEST_ID = 321
CSRF_VALUE = 'valid-overtime-csrf'


class FakeCursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(
        self,
        *,
        active_approvers=None,
        admins=(),
        owner_id='applicant',
        request_exists=True,
        fail_on=None,
    ):
        self.active_approvers = set(active_approvers or {'approver'})
        self.admins = set(admins)
        self.owner_id = owner_id
        self.request_exists = request_exists
        self.fail_on = fail_on
        self.queries = []
        self.inserts = []
        self.committed = False
        self.rolled_back = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.committed = exc_type is None
        self.rolled_back = exc_type is not None
        return False

    def execute(self, query, params=()):
        normalized = ' '.join(query.split())
        params = tuple(params)
        self.queries.append((normalized, params))

        if normalized.startswith('SELECT 1 FROM workflow_admins'):
            return FakeCursor(
                {'user_id': params[0]} if params[0] in self.admins else None
            )
        if normalized.startswith('SELECT user_id FROM workflow_approvers'):
            return FakeCursor(
                {'user_id': params[0]}
                if params[0] in self.active_approvers
                else None
            )
        if normalized.startswith('INSERT INTO public.overtime_requests'):
            self.inserts.append((normalized, params))
            if self.fail_on == 'request':
                raise psycopg.OperationalError('mock request insert failure')
            return FakeCursor({'request_id': REQUEST_ID})
        if normalized.startswith(
            'INSERT INTO public.overtime_request_history'
        ):
            self.inserts.append((normalized, params))
            if self.fail_on == 'history':
                raise psycopg.OperationalError('mock history insert failure')
            return FakeCursor()
        if normalized.startswith(
            'SELECT request_id FROM public.overtime_requests'
        ):
            request_id, applicant_id = params
            if (self.request_exists and request_id == REQUEST_ID
                    and applicant_id == self.owner_id):
                return FakeCursor({'request_id': request_id})
            return FakeCursor()
        raise AssertionError(f'Unexpected mocked SQL: {normalized}')


def session_headers(user_id='applicant', csrf=CSRF_VALUE):
    payload = base64.b64encode(
        json.dumps({
            'user_id': user_id,
            'overtime_csrf': csrf,
        }).encode('utf-8')
    )
    cookie = TimestampSigner(SESSION_SECRET).sign(payload).decode('ascii')
    return {'cookie': f'lw_session={cookie}'}


def application_form(**overrides):
    values = {
        'csrf_token': CSRF_VALUE,
        'approver_user_id': 'approver',
        'approval_deadline': '',
        'overtime_date': '2026-12-25',
        'start_time': '18:00',
        'end_time': '',
        'work_description': '月次資料を作成',
        'overtime_reason': '締切対応のため',
    }
    values.update(overrides)
    return values


@pytest.fixture
def client():
    test_client = TestClient(app, follow_redirects=False)
    yield test_client
    test_client.close()


def patch_db(monkeypatch, connection):
    monkeypatch.setattr(overtime_workflow, 'db', lambda: connection)


def test_application_form_uses_existing_approver_apis_and_shared_script(client):
    anonymous = client.get('/apply/overtime')
    assert anonymous.status_code == 303
    assert anonymous.headers['location'] == '/auth/login'

    response = client.get(
        '/apply/overtime',
        headers=session_headers(),
    )

    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert '<h1>残業届</h1>' in response.text
    assert 'name="approver_user_id"' in response.text
    assert "fetch('/api/approvers'" in response.text
    assert '/static/default_approver.js?v=2' in response.text
    assert 'name="approval_deadline"' in response.text
    assert 'name="overtime_date"' in response.text
    assert 'name="start_time"' in response.text
    assert 'name="end_time"' in response.text
    assert 'name="work_description"' in response.text
    assert 'name="overtime_reason"' in response.text
    assert 'name="title"' not in response.text
    assert 'name="department"' not in response.text
    assert 'name="applicant_user_id"' not in response.text


def test_submit_registers_request_and_applied_history(client, monkeypatch):
    connection = FakeConnection()
    patch_db(monkeypatch, connection)

    response = client.post(
        '/apply/overtime/submit',
        data=application_form(),
        headers=session_headers(),
    )

    assert response.status_code == 303
    assert response.headers['location'] == (
        f'/apply/overtime/complete/{REQUEST_ID}'
    )
    assert connection.committed
    assert not connection.rolled_back
    assert len(connection.inserts) == 2

    request_query, request_params = connection.inserts[0]
    assert all(
        f'{column}' in request_query
        for column in (
            'applicant_user_id', 'approver_user_id', 'approval_deadline',
            'overtime_date', 'start_time', 'end_time', 'work_description',
            'overtime_reason',
        )
    )
    assert 'title' not in request_query
    assert 'department' not in request_query
    request_columns = request_query.split('(', 1)[1].split(')', 1)[0]
    assert all(
        column not in request_columns
        for column in ('request_id', 'applied_at', 'status', 'updated_at')
    )
    assert request_params == (
        'applicant',
        'approver',
        None,
        date(2026, 12, 25),
        time(18, 0),
        None,
        '月次資料を作成',
        '締切対応のため',
    )

    history_query, history_params = connection.inserts[1]
    assert 'action, old_status, new_status' in history_query
    assert "'APPLIED',NULL,'PENDING'" in history_query
    assert history_params == (REQUEST_ID, 'applicant')


def test_optional_deadline_and_end_time_are_saved_when_supplied(
    client, monkeypatch
):
    connection = FakeConnection()
    patch_db(monkeypatch, connection)

    response = client.post(
        '/apply/overtime/submit',
        data=application_form(
            approval_deadline='2026-12-31',
            end_time='20:30',
        ),
        headers=session_headers(),
    )

    assert response.status_code == 303
    assert connection.inserts[0][1][2:6] == (
        date(2026, 12, 31),
        date(2026, 12, 25),
        time(18, 0),
        time(20, 30),
    )


def test_admin_can_select_self_as_approver(client, monkeypatch):
    connection = FakeConnection(
        active_approvers={'applicant'},
        admins={'applicant'},
    )
    patch_db(monkeypatch, connection)

    response = client.post(
        '/apply/overtime/submit',
        data=application_form(approver_user_id='applicant'),
        headers=session_headers(),
    )

    assert response.status_code == 303
    assert any(
        'FROM workflow_admins' in query for query, _ in connection.queries
    )
    assert connection.inserts[0][1][0:2] == ('applicant', 'applicant')


def test_non_admin_cannot_select_self_as_approver(client, monkeypatch):
    connection = FakeConnection(active_approvers={'applicant'})
    patch_db(monkeypatch, connection)

    response = client.post(
        '/apply/overtime/submit',
        data=application_form(approver_user_id='applicant'),
        headers=session_headers(),
    )

    assert response.status_code == 403
    assert connection.inserts == []
    assert connection.rolled_back


def test_inactive_or_unknown_approver_is_rejected(client, monkeypatch):
    connection = FakeConnection(active_approvers={'someone-else'})
    patch_db(monkeypatch, connection)

    response = client.post(
        '/apply/overtime/submit',
        data=application_form(approver_user_id='inactive'),
        headers=session_headers(),
    )

    assert response.status_code == 422
    assert connection.inserts == []
    assert connection.rolled_back


def test_submit_requires_login(client):
    response = client.post(
        '/apply/overtime/submit',
        data=application_form(),
    )

    assert response.status_code == 401


def test_submit_rejects_invalid_csrf_before_database_access(client, monkeypatch):
    def unexpected_db():
        pytest.fail('Database should not be accessed for invalid CSRF')

    monkeypatch.setattr(overtime_workflow, 'db', unexpected_db)

    response = client.post(
        '/apply/overtime/submit',
        data=application_form(csrf_token='invalid'),
        headers=session_headers(),
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    ('field', 'value'),
    [
        ('approver_user_id', ''),
        ('approval_deadline', '2026-02-30'),
        ('overtime_date', '2026-02-30'),
        ('overtime_date', '20261225'),
        ('start_time', ''),
        ('start_time', '9:00'),
        ('start_time', '25:00'),
        ('start_time', '18:00:00'),
        ('end_time', '9:00'),
        ('end_time', '24:00'),
        ('work_description', ' \t '),
        ('work_description', 'x' * 2001),
        ('overtime_reason', '\n '),
        ('overtime_reason', 'x' * 2001),
    ],
)
def test_submit_rejects_invalid_input_before_database_access(
    client, monkeypatch, field, value
):
    def unexpected_db():
        pytest.fail('Database should not be accessed for invalid input')

    monkeypatch.setattr(overtime_workflow, 'db', unexpected_db)

    response = client.post(
        '/apply/overtime/submit',
        data=application_form(**{field: value}),
        headers=session_headers(),
    )

    assert response.status_code == 422


def test_submit_rejects_missing_required_field(client, monkeypatch):
    def unexpected_db():
        pytest.fail('Database should not be accessed for invalid input')

    monkeypatch.setattr(overtime_workflow, 'db', unexpected_db)
    values = application_form()
    values.pop('work_description')

    response = client.post(
        '/apply/overtime/submit',
        data=values,
        headers=session_headers(),
    )

    assert response.status_code == 422


def test_database_connection_failure_returns_service_error(client, monkeypatch):
    def failed_db():
        raise psycopg.OperationalError('mock connection failure')

    monkeypatch.setattr(overtime_workflow, 'db', failed_db)

    response = client.post(
        '/apply/overtime/submit',
        data=application_form(),
        headers=session_headers(),
    )

    assert response.status_code == 503


def test_request_insert_failure_returns_service_error_and_rolls_back(
    client, monkeypatch
):
    connection = FakeConnection(fail_on='request')
    patch_db(monkeypatch, connection)

    response = client.post(
        '/apply/overtime/submit',
        data=application_form(),
        headers=session_headers(),
    )

    assert response.status_code == 503
    assert connection.rolled_back
    assert not connection.committed
    assert len(connection.inserts) == 1


def test_history_insert_failure_rolls_back_request(client, monkeypatch):
    connection = FakeConnection(fail_on='history')
    patch_db(monkeypatch, connection)

    response = client.post(
        '/apply/overtime/submit',
        data=application_form(),
        headers=session_headers(),
    )

    assert response.status_code == 503
    assert connection.rolled_back
    assert not connection.committed
    assert [query.split()[2] for query, _ in connection.inserts] == [
        'public.overtime_requests',
        'public.overtime_request_history',
    ]


def test_complete_page_is_available_to_applicant_only(client, monkeypatch):
    connection = FakeConnection(owner_id='applicant')
    patch_db(monkeypatch, connection)

    response = client.get(
        f'/apply/overtime/complete/{REQUEST_ID}',
        headers=session_headers(),
    )

    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert '残業届を受け付けました' in response.text
    assert f'申請番号：{REQUEST_ID}' in response.text
    assert '状態：申請中' in response.text
    assert 'href="/apply"' in response.text


def test_complete_page_requires_login(client):
    response = client.get(f'/apply/overtime/complete/{REQUEST_ID}')

    assert response.status_code == 303
    assert response.headers['location'] == '/auth/login'


@pytest.mark.parametrize(
    ('owner_id', 'request_exists'),
    [('another-user', True), ('applicant', False)],
)
def test_complete_page_hides_other_or_missing_request(
    client, monkeypatch, owner_id, request_exists
):
    connection = FakeConnection(
        owner_id=owner_id,
        request_exists=request_exists,
    )
    patch_db(monkeypatch, connection)

    response = client.get(
        f'/apply/overtime/complete/{REQUEST_ID}',
        headers=session_headers(),
    )

    assert response.status_code == 404
    assert '残業届を受け付けました' not in response.text


def test_new_routes_are_registered_once():
    routes = [
        (method, route.path)
        for route in app.routes
        if isinstance(route, APIRoute)
        for method in route.methods
        if method not in {'HEAD', 'OPTIONS'}
    ]
    expected = [
        ('GET', '/apply/overtime'),
        ('POST', '/apply/overtime/submit'),
        ('GET', '/apply/overtime/complete/{request_id}'),
    ]
    for route in expected:
        assert routes.count(route) == 1
    positions = [routes.index(route) for route in expected]
    assert positions == sorted(positions)
