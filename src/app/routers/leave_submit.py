"""休暇申請登録。schema.sql の leave_requests / leave_request_history / leave_notifications に対応。"""
import os
import secrets
from datetime import date
from decimal import Decimal, InvalidOperation
from html import escape

import psycopg
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from psycopg.rows import dict_row

router = APIRouter()
LEAVE_TYPES = {'paid': '有給休暇', 'summer': '夏季休暇', 'special': '特別休暇', 'absence': '欠勤'}


def require_user(request: Request) -> str:
    user_id = request.session.get('user_id')
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(status_code=401, detail='ログインが必要です。/auth/login からログインしてください。')
    return user_id


@router.post('/apply/leave/submit', response_class=HTMLResponse)
def submit_leave(
    request: Request,
    csrf_token: str = Form(...),
    approver_id: str = Form(...),
    approval_deadline: date = Form(...),
    leave_type: str = Form(...),
    leave_date: date = Form(...),
    leave_days: str = Form(...),
    reason: str = Form(''),
):
    user_id = require_user(request)
    expected = request.session.get('leave_csrf')
    if not isinstance(expected, str) or not secrets.compare_digest(expected, csrf_token):
        raise HTTPException(status_code=403, detail='申請画面を開き直してください（CSRF検証エラー）')
    # CSRFトークンを一度だけ使用する。失敗時は画面を再表示して再申請。
    request.session.pop('leave_csrf', None)

    if not approver_id or len(approver_id) > 255 or approver_id == user_id:
        raise HTTPException(422, '承認者の指定が不正です')
    if leave_type not in LEAVE_TYPES:
        raise HTTPException(422, '休暇種類が不正です')
    if approval_deadline < date.today():
        raise HTTPException(422, '承認期限は本日以降を指定してください')
    if len(reason) > 2000:
        raise HTTPException(422, '理由は2000文字以内で入力してください')
    try:
        days = Decimal(leave_days)
    except InvalidOperation:
        raise HTTPException(422, '休暇日数が不正です')
    if not days.is_finite() or not (Decimal('0.5') <= days <= Decimal('365')) or days % Decimal('0.5') != 0:
        raise HTTPException(422, '休暇日数は0.5日単位で指定してください')

    if not os.getenv('DATABASE_URL'):
        raise HTTPException(503, 'DATABASE_URLが未設定です')
    try:
        with psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row, connect_timeout=10) as conn:
            # 接続コンテキストは成功時commit、例外時rollback。
            approver = conn.execute(
                'SELECT user_id FROM workflow_approvers WHERE user_id=%s AND is_active=TRUE',
                (approver_id,),
            ).fetchone()
            if not approver:
                raise HTTPException(422, '選択した承認者は現在利用できません')
            row = conn.execute(
                '''INSERT INTO leave_requests
                   (applicant_user_id, approver_user_id, approval_deadline,
                    leave_type, leave_date, leave_days, reason)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)
                   RETURNING request_id''',
                (user_id, approver_id, approval_deadline, leave_type, leave_date, days, reason),
            ).fetchone()
            request_id = row['request_id']
            conn.execute(
                '''INSERT INTO leave_request_history
                   (request_id, actor_user_id, action, old_status, new_status)
                   VALUES (%s,%s,'APPLIED',NULL,'PENDING')''',
                (request_id, user_id),
            )
            conn.execute(
                '''INSERT INTO leave_notifications
                   (request_id, recipient_user_id, event_type)
                   VALUES (%s,%s,'APPLIED')''',
                (request_id, approver_id),
            )
    except psycopg.Error as exc:
        raise HTTPException(503, 'データベースへの登録に失敗しました') from exc

    # 画面の二重送信を避けるためPRGパターンを利用。
    return RedirectResponse(f'/apply/leave/complete/{request_id}', status_code=303)


@router.get('/apply/leave/complete/{request_id}', response_class=HTMLResponse)
def leave_complete(request: Request, request_id: int):
    user_id = require_user(request)
    try:
        with psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row, connect_timeout=10) as conn:
            row = conn.execute(
                '''SELECT request_id, leave_date, status FROM leave_requests
                   WHERE request_id=%s AND applicant_user_id=%s''',
                (request_id, user_id),
            ).fetchone()
    except psycopg.Error as exc:
        raise HTTPException(503, '登録結果を確認できません') from exc
    if not row:
        raise HTTPException(404, '申請が見つかりません')
    return HTMLResponse(f'''<!doctype html><html lang="ja"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>申請受付完了</title><link rel="stylesheet" href="/static/style.css"></head>
<body><main class="page"><div class="card"><h1>休暇申請を受け付けました</h1>
<p>申請番号：{row['request_id']}</p><p>休暇日：{escape(str(row['leave_date']))}</p>
<p>状態：承認待ち</p><p class="note">承認者へのLINE WORKS通知は送信待ちとして登録しました。</p>
<div class="actions"><a class="btn secondary" href="/apply">申請メニューに戻る</a></div>
</div></main></body></html>''', headers={'Cache-Control': 'no-store'})
