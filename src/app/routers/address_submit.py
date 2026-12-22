"""住所変更申請登録。管理者本人の承認者指定を許可。通勤届への連携を維持。"""
import logging
import os
import secrets
from datetime import date
from html import escape
from urllib.parse import urlencode
import psycopg
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from app.core.database import connect
from app.routers.self_approval_policy import validate_self_approver

router = APIRouter()
log = logging.getLogger(__name__)
ADDRESS_TYPES = {'own', 'rent', 'parent', 'company_house', 'company_contract'}

@router.post('/apply/address/submit', response_class=HTMLResponse)
def submit_address(
    request: Request,
    csrf_token: str = Form(...),
    approver_id: str = Form(...),
    approval_deadline: date = Form(...),
    change_date: date = Form(...),
    address_type: str = Form(...),
    commute_change: str | None = Form(None),
    nearest_station: str = Form(''),
    new_address: str = Form(...),
    old_address: str = Form(''),
):
    user = request.session.get('user_id')
    if not isinstance(user, str) or not user:
        raise HTTPException(401, 'ログインが必要です')
    token = request.session.get('address_csrf')
    if not isinstance(token, str) or not secrets.compare_digest(token, csrf_token):
        raise HTTPException(403, '確認トークンが無効です。申請画面を開き直してください')
    if address_type not in ADDRESS_TYPES:
        raise HTTPException(422, '住所形態が不正です')
    if not approver_id or len(approver_id) > 255:
        raise HTTPException(422, '承認者の指定が不正です')
    if not new_address.strip():
        raise HTTPException(422, '新住所を入力してください')
    if len(new_address) > 2000 or len(old_address) > 2000 or len(nearest_station) > 200:
        raise HTTPException(422, '入力文字数が上限を超えています')
    url = os.getenv('DATABASE_URL')
    if not url:
        raise HTTPException(503, 'DATABASE_URLが未設定です')
    try:
        with connect(url, connect_timeout=10) as conn:
            # 申請者本人を承認者にできるのはworkflow_admins登録者のみ。
            validate_self_approver(conn, user, approver_id)
            if not conn.execute(
                'SELECT 1 FROM workflow_approvers WHERE user_id=%s AND is_active=TRUE',
                (approver_id,),
            ).fetchone():
                raise HTTPException(422, '承認者が見つかりません')
            row = conn.execute('''INSERT INTO address_requests
                (applicant_user_id, approver_user_id, approval_deadline, change_date,
                 address_type, commute_change, nearest_station, new_address, old_address)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING request_id''',
                (user, approver_id, approval_deadline, change_date, address_type,
                 commute_change is not None, nearest_station.strip(),
                 new_address.strip(), old_address.strip())).fetchone()
            request_id = row[0]
            conn.execute('''INSERT INTO address_request_history
                (request_id, actor_user_id, action, old_status, new_status)
                VALUES (%s,%s,'APPLIED',NULL,'PENDING')''', (request_id, user))
    except psycopg.Error as exc:
        log.exception('住所変更申請DB登録失敗: SQLSTATE=%s', getattr(exc, 'sqlstate', None))
        raise HTTPException(503, '住所変更申請の登録に失敗しました') from exc
    request.session.pop('address_csrf', None)
    commute_link = ''
    if commute_change is not None:
        href = '/apply/commute?' + urlencode({'address_request_id': request_id})
        commute_link = ('<p>通勤経路の変更が必要です。続けて通勤定期代変更届を入力してください。</p>'
                        f'<a class="btn primary" href="{escape(href, quote=True)}">通勤定期代変更届へ進む</a>')
    return HTMLResponse('''<!doctype html><html lang="ja"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <link rel="stylesheet" href="/static/style.css"><title>住所変更申請完了</title></head>
    <body><main class="page"><section class="card"><h1>住所変更申請を登録しました</h1>
    <p>申請番号：''' + escape(str(request_id)) + '''</p><p>状態：申請中</p>
    <div class="actions">''' + commute_link + '''<a class="btn secondary" href="/apply">申請メニューへ戻る</a></div>
    </section></main></body></html>''', headers={'Cache-Control': 'no-store'})
