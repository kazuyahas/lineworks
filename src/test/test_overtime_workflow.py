"""残業届の登録・完了・取り下げのHTTP回帰テスト（実DB接続なし）。"""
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

TOKEN = 'overtime-test-csrf'
RID = 832


def headers(user='applicant', token=TOKEN):
    session = {}
    if user is not None:
        session['user_id'] = user
    if token is not None:
        session['overtime_csrf'] = token
    payload = base64.b64encode(json.dumps(session).encode('utf-8'))
    cookie = TimestampSigner(os.environ['SESSION_SECRET']).sign(payload).decode('ascii')
    return {'cookie': f'lw_session={cookie}'}


class Result:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class FakeDB:
    def __init__(self, *, exists=True, active=True, pending=True):
        self.exists = exists
        self.active = active
        self.pending = pending
        self.queries = []
        self.history = []
        self.committed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.committed = exc_type is None
        return False

    def execute(self, sql, params=()):
        q = ' '.join(sql.split())
        self.queries.append((q, tuple(params)))
        if 'FROM workflow_approvers' in q:
            return Result({'user_id': 'approver'} if self.active else None)
        if q.startswith('INSERT INTO public.overtime_requests'):
            return Result({'request_id': RID})
        if q.startswith('SELECT request_id FROM public.overtime_requests'):
            return Result({'request_id': RID} if self.exists else None)
        if q.startswith('UPDATE public.overtime_requests'):
            return Result({'request_id': RID} if self.exists and self.pending else None)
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
    # このテストは承認者本人指定の既存ポリシーを変更せず、DB依存だけを除外する。
    monkeypatch.setattr(overtime_workflow, 'validate_self_approver', lambda *args: None)
    return conn


def valid_form():
    return {
        'csrf_token': TOKEN,
        'approver_user_id': 'approver',
        'approval_deadline': '2027-01-31',
        'overtime_date': '2026-12-25',
        'start_time': '18:00',
        'end_time': '20:00',
        'work_description': '月次処理',
        'overtime_reason': '締切対応',
    }


def test_form_requires_login(client):
    response = client.get('/apply/overtime', headers=headers(user=None))
    assert response.status_code == 303
    assert response.headers['location'] == '/auth/login'


def test_form_renders(client):
    response = client.get('/apply/overtime', headers=headers())
    assert response.status_code == 200
    assert '残業届' in response.text
    assert 'action="/apply/overtime/submit"' in response.text
    assert 'name="approver_user_id"' in response.text


def test_submit_success(client, fake):
    response = client.post('/apply/overtime/submit', data=valid_form(), headers=headers())
    assert response.status_code == 303
    assert response.headers['location'] == f'/apply/overtime/complete/{RID}'
    insert = next((q, p) for q, p in fake.queries if q.startswith('INSERT INTO public.overtime_requests'))
    assert insert[1][0] == 'applicant'
    assert insert[1][1] == 'approver'
    assert insert[1][3] == date(2026, 12, 25)
    assert insert[1][4] == time(18, 0)
    assert insert[1][5] == time(20, 0)
    assert len(fake.history) == 1
    assert "'APPLIED'" in fake.history[0][0]
    assert fake.committed


@pytest.mark.parametrize('change', [
    {'approver_user_id': ''},
    {'overtime_date': '2026-02-30'},
    {'start_time': '25:00'},
    {'end_time': '99:00'},
    {'work_description': '  '},
    {'overtime_reason': ''},
    {'work_description': 'x' * 2001},
])
def test_submit_invalid_input_does_not_write(client, fake, change):
    form = valid_form()
    form.update(change)
    response = client.post('/apply/overtime/submit', data=form, headers=headers())
    assert response.status_code == 422
    assert not fake.queries


def test_submit_invalid_csrf_does_not_write(client, fake):
    form = valid_form()
    form['csrf_token'] = 'incorrect'
    response = client.post('/apply/overtime/submit', data=form, headers=headers())
    assert response.status_code == 403
    assert not fake.queries


def test_submit_requires_login(client, fake):
    response = client.post('/apply/overtime/submit', data=valid_form(), headers=headers(user=None))
    assert response.status_code == 401
    assert not fake.queries


def test_submit_inactive_approver(client, fake):
    fake.active = False
    response = client.post('/apply/overtime/submit', data=valid_form(), headers=headers())
    assert response.status_code == 422
    assert not fake.history


def test_complete_own_request(client, fake):
    response = client.get(f'/apply/overtime/complete/{RID}', headers=headers())
    assert response.status_code == 200
    assert '残業届を受け付けました' in response.text
    assert f'申請番号：{RID}' in response.text
    assert fake.queries[-1][1] == (RID, 'applicant')


def test_complete_missing_or_other_request(client, fake):
    fake.exists = False
    response = client.get(f'/apply/overtime/complete/{RID}', headers=headers())
    assert response.status_code == 404


def test_withdraw_success(client, fake):
    response = client.post(
        f'/apply/overtime/{RID}/withdraw',
        data={'csrf_token': TOKEN}, headers=headers(),
    )
    assert response.status_code == 303
    assert response.headers['location'] == '/apply/my?kind=overtime'
    update = next((q, p) for q, p in fake.queries if q.startswith('UPDATE public.overtime_requests'))
    assert "status='PENDING'" in update[0]
    assert update[1] == (RID, 'applicant')
    assert len(fake.history) == 1
    assert "'WITHDRAW'" in fake.history[0][0]
    assert fake.committed


def test_withdraw_processed_request(client, fake):
    fake.pending = False
    response = client.post(
        f'/apply/overtime/{RID}/withdraw',
        data={'csrf_token': TOKEN}, headers=headers(),
    )
    assert response.status_code == 409
    assert not fake.history
    assert not fake.committed


def test_withdraw_invalid_csrf(client, fake):
    response = client.post(
        f'/apply/overtime/{RID}/withdraw',
        data={'csrf_token': 'wrong'}, headers=headers(),
    )
    assert response.status_code == 403
    assert not fake.queries


def test_withdraw_requires_login(client, fake):
    response = client.post(
        f'/apply/overtime/{RID}/withdraw',
        data={'csrf_token': TOKEN}, headers=headers(user=None),
    )
    assert response.status_code == 401
    assert not fake.queries
