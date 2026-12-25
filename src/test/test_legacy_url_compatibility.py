"""Regression tests for legacy and current application entry URLs."""
import base64
import json
import os
from contextlib import contextmanager

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner

os.environ.setdefault('SESSION_SECRET', 'route-test-only-not-for-production')
SESSION_SECRET = os.environ['SESSION_SECRET']

from app.main import app
from app.routers import application_list, bank_submit, late_early_workflow, name_change_submit


EXPECTED_ROUTE_ORDER = (
    ('POST', '/admin/register_menu'),
    ('POST', '/admin/start_work_menu'),
    ('GET', '/admin/users'),
    ('GET', '/api/approvers'),
    ('GET', '/auth/login'),
    ('GET', '/auth/callback'),
    ('GET', '/auth/me'),
    ('POST', '/auth/logout'),
    ('GET', '/api/default-approver'),
    ('POST', '/apply/admin/default-approver'),
    ('GET', '/apply/admin/approvers'),
    ('GET', '/apply'),
    ('GET', '/apply/holidaywork'),
    ('POST', '/apply/holidaywork/submit'),
    ('GET', '/apply/holidaywork/complete/{request_id}'),
    ('GET', '/apply/holidaywork/{request_id}/edit'),
    ('POST', '/apply/holidaywork/{request_id}/edit'),
    ('POST', '/apply/holidaywork/{request_id}/withdraw'),
    ('GET', '/apply/overtime'),
    ('POST', '/apply/overtime/submit'),
    ('GET', '/apply/overtime/complete/{request_id}'),
    ('POST', '/apply/overtime/{request_id}/withdraw'),
    ('GET', '/apply/overtime/{request_id}/edit'),
    ('POST', '/apply/overtime/{request_id}/edit'),
    ('GET', '/apply/leave'),
    ('GET', '/apply/commute'),
    ('POST', '/apply/admin/approvers/{operation}'),
    ('GET', '/apply/address'),
    ('GET', '/apply/name'),
    ('GET', '/apply/bank'),
    ('GET', '/apply/late'),
    ('GET', '/apply/my'),
    ('GET', '/apply/approvals'),
    ('POST', '/apply/approvals/{kind}/{request_id}/decision'),
    ('POST', '/apply/approvals/{kind}/{request_id}/undo'),
    ('POST', '/apply/leave/submit'),
    ('GET', '/apply/leave/complete/{request_id}'),
    ('GET', '/apply/leave/edit'),
    ('GET', '/apply/leave/{request_id}/edit'),
    ('POST', '/apply/leave/{request_id}/edit'),
    ('POST', '/apply/leave/{request_id}/withdraw'),
    ('POST', '/apply/address/submit'),
    ('GET', '/apply/address/edit'),
    ('GET', '/apply/address/{request_id}/edit'),
    ('POST', '/apply/address/{request_id}/edit'),
    ('POST', '/apply/address/{request_id}/withdraw'),
    ('GET', '/apply/name-change'),
    ('POST', '/apply/name-change/submit'),
    ('GET', '/apply/name-change/complete'),
    ('GET', '/apply/name-change/{request_id}/edit'),
    ('POST', '/apply/name-change/{request_id}/edit'),
    ('POST', '/apply/name-change/{request_id}/withdraw'),
    ('POST', '/apply/commute/submit'),
    ('GET', '/apply/commute/complete'),
    ('GET', '/apply/commute/{rid}/complete'),
    ('GET', '/apply/commute/{rid}/edit'),
    ('POST', '/apply/commute/{rid}/edit'),
    ('POST', '/apply/commute/{rid}/withdraw'),
    ('GET', '/apply/commute/approvals'),
    ('POST', '/apply/commute/{rid}/decision'),
    ('GET', '/apply/commute/mine'),
    ('GET', '/apply/bank/new'),
    ('POST', '/apply/bank/submit'),
    ('GET', '/apply/bank/complete'),
    ('GET', '/apply/bank/{request_id}/edit'),
    ('POST', '/apply/bank/{request_id}/edit'),
    ('POST', '/apply/bank/{request_id}/withdraw'),
    ('GET', '/api/bank-lookup/banks/{bank_code}'),
    ('GET', '/api/bank-lookup/banks/{bank_code}/branches/{branch_code}'),
    ('GET', '/apply/late-early/new'),
    ('POST', '/apply/late-early/submit'),
    ('GET', '/apply/late-early/complete'),
    ('GET', '/apply/late-early/{request_id}/edit'),
    ('POST', '/apply/late-early/{request_id}/edit'),
    ('POST', '/apply/late-early/{request_id}/withdraw'),
    ('GET', '/apply/late-early/approvals'),
    ('POST', '/apply/late-early/{request_id}/decision'),
    ('GET', '/apply/hr/approved'),
    ('GET', '/apply/hr/approved/{kind}/{request_id}'),
    ('GET', '/health'),
)


def registered_routes():
    return [
        (method, route.path)
        for route in app.routes
        if isinstance(route, APIRoute)
        for method in sorted(route.methods)
        if method not in {'HEAD', 'OPTIONS'}
    ]


def session_headers(user_id='route-test-user'):
    payload = base64.b64encode(
        json.dumps({'user_id': user_id}).encode('utf-8')
    )
    cookie = TimestampSigner(SESSION_SECRET).sign(payload).decode('ascii')
    return {'cookie': f'lw_session={cookie}'}


@pytest.fixture
def client():
    test_client = TestClient(app, follow_redirects=False)
    yield test_client
    test_client.close()


class FakeCursor:
    def __init__(self, rows=(), row=None):
        self.rows = list(rows)
        self.row = row

    def fetchall(self):
        return self.rows

    def fetchone(self):
        if self.row is not None:
            return self.row
        return self.rows[0] if self.rows else None


class FakeConnection:
    def __init__(self, approvers, user_row=None):
        self.approvers = approvers
        self.user_row = user_row
        self.calls = []

    def execute(self, query, params=()):
        self.calls.append((query, params))
        if 'FROM workflow_approvers' in query:
            return FakeCursor(rows=self.approvers)
        if 'FROM workflow_users' in query:
            return FakeCursor(row=self.user_row)
        raise AssertionError(f'Unexpected mocked query: {query}')


@contextmanager
def fake_connection(connection):
    yield connection


def test_all_80_routes_keep_registration_order():
    routes = registered_routes()
    assert len(routes) == 80
    assert routes == list(EXPECTED_ROUTE_ORDER)


def test_legacy_and_current_methods_are_registered():
    routes = set(registered_routes())
    expected = {
        ('GET', '/apply/address'),
        ('POST', '/apply/address/submit'),
        ('GET', '/apply/name'),
        ('GET', '/apply/name-change'),
        ('POST', '/apply/name-change/submit'),
        ('GET', '/apply/bank'),
        ('GET', '/apply/bank/new'),
        ('POST', '/apply/bank/submit'),
        ('GET', '/apply/late'),
        ('GET', '/apply/late-early/new'),
        ('POST', '/apply/late-early/submit'),
    }
    assert expected <= routes
    assert ('POST', '/apply/name/submit') not in routes


def test_late_early_application_list_links_to_current_form(client, monkeypatch):
    monkeypatch.setattr(application_list, 'fetch', lambda *args: ([], 0))
    monkeypatch.setattr(application_list, 'bank_display_fields', lambda rows, uid: {})

    response = client.get(
        '/apply/my?kind=late_early',
        headers=session_headers(),
    )

    assert response.status_code == 200
    assert 'href="/apply/late-early/new"' in response.text


def test_address_entry_requires_login_and_renders_current_form(client):
    anonymous = client.get('/apply/address')
    assert anonymous.status_code == 303
    assert anonymous.headers['location'] == '/auth/login'

    response = client.get('/apply/address', headers=session_headers())
    assert response.status_code == 200
    assert 'action="/apply/address/submit"' in response.text
    assert 'name="csrf_token"' in response.text


def test_name_alias_redirects_and_current_form_is_reachable(client, monkeypatch):
    redirect = client.get('/apply/name')
    assert redirect.status_code == 303
    assert redirect.headers['location'] == '/apply/name-change'

    anonymous = client.get('/apply/name-change')
    assert anonymous.status_code == 303
    assert anonymous.headers['location'] == '/auth/login'

    connection = FakeConnection(
        approvers=[{'user_id': 'approver-1', 'display_name': '承認者'}],
        user_row={'display_name': '申請者'},
    )
    monkeypatch.setattr(
        name_change_submit, 'connect', lambda: fake_connection(connection)
    )
    response = client.get('/apply/name-change', headers=session_headers())
    assert response.status_code == 200
    assert 'action="/apply/name-change/submit"' in response.text
    assert 'name="csrf_token"' in response.text


def test_bank_alias_auth_redirect_and_current_form(client, monkeypatch):
    anonymous = client.get('/apply/bank')
    assert anonymous.status_code == 303
    assert anonymous.headers['location'] == '/auth/login'

    redirect = client.get('/apply/bank', headers=session_headers())
    assert redirect.status_code == 303
    assert redirect.headers['location'] == '/apply/bank/new'

    connection = FakeConnection(approvers=[('approver-1', '承認者')])
    monkeypatch.setattr(bank_submit, 'db', lambda: fake_connection(connection))
    response = client.get('/apply/bank/new', headers=session_headers())
    assert response.status_code == 200
    assert 'action="/apply/bank/submit"' in response.text
    assert 'name="csrf"' in response.text


def test_late_alias_auth_redirect_and_current_form(client, monkeypatch):
    anonymous = client.get('/apply/late')
    assert anonymous.status_code == 303
    assert anonymous.headers['location'] == '/auth/login'

    redirect = client.get('/apply/late', headers=session_headers())
    assert redirect.status_code == 303
    assert redirect.headers['location'] == '/apply/late-early/new'

    connection = FakeConnection(
        approvers=[{'user_id': 'approver-1', 'display_name': '承認者'}]
    )
    monkeypatch.setattr(
        late_early_workflow, 'db', lambda: fake_connection(connection)
    )
    response = client.get('/apply/late-early/new', headers=session_headers())
    assert response.status_code == 200
    assert 'action="/apply/late-early/submit"' in response.text
    assert 'name="csrf"' in response.text
