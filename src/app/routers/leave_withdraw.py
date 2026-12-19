"""本人による承認待ち休暇申請の取り下げ。"""
import os
import secrets
import psycopg
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

router = APIRouter()

@router.post('/apply/leave/{request_id}/withdraw')
def withdraw_leave(request: Request, request_id: int, csrf_token: str = Form(...)):
    user_id = request.session.get('user_id')
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(401, 'ログインが必要です')
    expected = request.session.get('withdraw_csrf')
    if not isinstance(expected, str) or not secrets.compare_digest(expected, csrf_token):
        raise HTTPException(403, '確認トークンが無効です。一覧を開き直してください')
    if not os.getenv('DATABASE_URL'):
        raise HTTPException(503, 'DATABASE_URLが未設定です')
    try:
        with psycopg.connect(os.environ['DATABASE_URL'], connect_timeout=10) as conn:
            # UPDATEの条件に本人とPENDINGを含め、競合する承認処理との二重更新を防ぐ。
            row = conn.execute('''UPDATE leave_requests
                SET status='WITHDRAWN'
                WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING'
                RETURNING approver_user_id''', (request_id, user_id)).fetchone()
            if row is None:
                raise HTTPException(409, '申請が見つからないか、既に承認・却下・取り下げ済みです')
            conn.execute('''INSERT INTO leave_request_history
                (request_id, actor_user_id, action, old_status, new_status)
                VALUES (%s,%s,'WITHDRAWN','PENDING','WITHDRAWN')''', (request_id, user_id))
            # 通知テーブルには書き込まない。送信処理の仕様確定後に実装する。
    except psycopg.Error as exc:
        raise HTTPException(503, '取り下げ処理のDB更新に失敗しました') from exc
    return RedirectResponse('/apply/my', status_code=303)
