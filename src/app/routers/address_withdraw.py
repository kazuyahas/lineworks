"""住所変更申請の取り下げ: 本人・申請中のみ。"""
import os
import secrets
import psycopg
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from app.core.database import connect

router = APIRouter()

@router.post('/apply/address/{request_id}/withdraw')
def withdraw_address(request: Request, request_id: int, csrf_token: str = Form(...)):
    user = request.session.get('user_id')
    if not isinstance(user, str) or not user:
        raise HTTPException(401, 'ログインが必要です')
    expected = request.session.get('withdraw_csrf')
    if not isinstance(expected, str) or not secrets.compare_digest(expected, csrf_token):
        raise HTTPException(403, '確認トークンが無効です。一覧を開き直してください')
    url = os.getenv('DATABASE_URL')
    if not url:
        raise HTTPException(503, 'DATABASE_URLが未設定です')
    try:
        with connect(url, connect_timeout=10) as conn:
            result = conn.execute('''UPDATE address_requests
                SET status='WITHDRAWN', withdrawn_at=CURRENT_TIMESTAMP,
                    updated_at=CURRENT_TIMESTAMP
                WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING'
                RETURNING request_id''', (request_id, user)).fetchone()
            if not result:
                raise HTTPException(409, '申請が存在しないか、すでに処理済みです')
    except psycopg.Error as exc:
        raise HTTPException(503, '取り下げ処理に失敗しました') from exc
    return RedirectResponse('/apply/my', status_code=303)
