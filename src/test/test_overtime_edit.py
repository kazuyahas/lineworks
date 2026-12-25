"""残業届編集の権限・CSRF・状態遷移テスト。実DBを使用しない。"""
import base64
import json
import os
from datetime import date, time

import pytest
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner

os.environ.setdefault('SESSION_SECRET', 'route-test-only-not-for-production')
from app.main import app  # noqa: E402
from app.routers import overtime_workflow  # noqa: E402

RID = 832
TOKEN = 'edit-csrf'


def headers(user='applicant', csrf=TOKEN):
    session = {}
    if user is not None:
        session['user_id'] = user
    if csrf is not None:
        session['overtime_csrf'] = csrf
    payload = base64.b64encode(json.dumps(session).encode())
    cookie = TimestampSigner(os.environ['SESSION_SECRET']).sign(payload).decode()
    return {'cookie': f'lw_session={cookie}'}


class Result:
    def __init__(self, row=None, rows=()):
        self.row, self.rows = row, list(rows)

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class FakeDB:
    def __init__(self, exists=True, active=True):
        self.exists, self.active = exists, active
        self.queries, self.history = [], []
        self.committed = False
        self.request_row = {
            'request_id': RID, 'approver_user_id': 'approver',
            'approval_deadline': date(2027, 1, 31),
            'overtime_date': date(2026, 12, 25),
            'start_time': time(18), 'end_time': time(20),
            'work_description': '<b>月次処理</b>', 'overtime_reason': '締切対応',
        }

    def __enter__(self):
        return self

    def __exit__(self, typ, exc, tb):
        self.committed = typ is None
        return False

    def execute(self, sql, params=()):
        q = ' '.join(sql.split())
        self.queries.append((q, tuple(params)))
        if q.startswith('SELECT request_id,approver_user_id'):
            return Result(self.request_row if self.exists else None)
        if q.startswith('SELECT user_id,display_name FROM workflow_approvers'):
            return Result(rows=[{'user_id': 'approver', 'display_name': '承認者'}])
        if q.startswith('SELECT request_id FROM public.overtime_requests'):
            return Result({'request_id': RID} if self.exists else None)
        if q.startswith('SELECT 1 FROM workflow_approvers'):
            return Result({'ok': 1} if self.active else None)
        if q.startswith('UPDATE public.overtime_requests'):
            return Result({'request_id': RID} if self.exists else None)
        if q.startswith('INSERT INTO public.overtime_request_history'):
            self.history.append((q, tuple(params)))
            return Result()
        raise AssertionError(f'Unexpected SQL: {q}')


@pytest.fixture
def client():
    c = TestClient(app, follow_redirects=False)
    yield c
    c.close()


@pytest.fixture
def fake(monkeypatch):
    conn = FakeDB()
    monkeypatch.setattr(overtime_workflow, 'db', lambda: conn)
    monkeypatch.setattr(overtime_workflow, 'validate_self_approver', lambda *args: None)
    return conn


def form():
    return {
        'csrf_token': TOKEN, 'approver_user_id': 'approver',
        'approval_deadline': '2027-01-31', 'overtime_date': '2026-12-25',
        'start_time': '18:00', 'end_time': '20:00',
        'work_description': '月次処理', 'overtime_reason': '締切対応',
    }


def test_edit_form_escapes_content(client, fake):
    response = client.get(f'/apply/overtime/{RID}/edit', headers=headers())
    assert response.status_code == 200
    assert '残業届の編集' in response.text
    assert '&lt;b&gt;月次処理&lt;/b&gt;' in response.text
    assert f'action="/apply/overtime/{RID}/edit"' in response.text


def test_edit_form_missing_request(client, fake):
    fake.exists = False
    assert client.get(f'/apply/overtime/{RID}/edit', headers=headers()).status_code == 404


def test_edit_form_requires_login(client, fake):
    response = client.get(f'/apply/overtime/{RID}/edit', headers=headers(user=None))
    assert response.status_code == 303
    assert not fake.queries


def test_edit_updates_and_writes_history(client, fake):
    response = client.post(f'/apply/overtime/{RID}/edit', data=form(), headers=headers())
    assert response.status_code == 303
    assert response.headers['location'] == '/apply/my?kind=overtime'
    update = next((q, p) for q, p in fake.queries if q.startswith('UPDATE public.overtime_requests'))
    assert "status='PENDING'" in update[0]
    assert update[1][-2:] == (RID, 'applicant')
    assert len(fake.history) == 1
    assert "'EDIT'" in fake.history[0][0]
    assert fake.committed


def test_edit_processed_or_foreign_request_rejected(client, fake):
    fake.exists = False
    response = client.post(f'/apply/overtime/{RID}/edit', data=form(), headers=headers())
    assert response.status_code == 409
    assert not fake.history


def test_edit_invalid_csrf_does_not_access_db(client, fake):
    data = form()
    data['csrf_token'] = 'invalid'
    response = client.post(f'/apply/overtime/{RID}/edit', data=data, headers=headers())
    assert response.status_code == 403
    assert not fake.queries


@pytest.mark.parametrize('change', [
    {'overtime_date': '2026-02-30'},
    {'start_time': '25:00'},
    {'work_description': ' '},
    {'overtime_reason': ''},
])
def test_edit_invalid_data_does_not_access_db(client, fake, change):
    data = form()
    data.update(change)
    response = client.post(f'/apply/overtime/{RID}/edit', data=data, headers=headers())
    assert response.status_code == 422
    assert not fake.queries


def test_edit_inactive_approver_rejected(client, fake):
    fake.active = False
    response = client.post(f'/apply/overtime/{RID}/edit', data=form(), headers=headers())
    assert response.status_code == 422
    assert not fake.history


def test_edit_post_requires_login(client, fake):
    response = client.post(f'/apply/overtime/{RID}/edit', data=form(), headers=headers(user=None))
    assert response.status_code == 401
    assert not fake.queries


def test_default_deadline_three_calendar_months():
    assert overtime_workflow.default_approval_deadline(date(2026, 12, 25)) == date(2027, 3, 25)
    assert overtime_workflow.default_approval_deadline(date(2027, 1, 31)) == date(2027, 4, 30)
    assert overtime_workflow.default_approval_deadline(date(2026, 11, 30)) == date(2027, 2, 28)
