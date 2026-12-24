"""休暇申請の取り下げAPI。app/routers/leave_withdraw.py に配置。"""
import logging
import os
import secrets

import psycopg
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from app.core.database import connect

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post('/apply/leave/{request_id}/withdraw')
def withdraw_leave(request: Request, request_id: int, csrf_token: str = Form(...)):
    user_id = request.session.get('user_id')
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(status_code=401, detail='ログインが必要です')

    expected = request.session.get('withdraw_csrf')
    if not isinstance(expected, str) or not secrets.compare_digest(expected, csrf_token):
        raise HTTPException(status_code=403, detail='確認トークンが無効です。一覧を開き直してください')

    database_url = os.getenv('DATABASE_URL')
    if not database_url:
        raise HTTPException(status_code=503, detail='DATABASE_URLが未設定です')

    try:
        with connect(database_url, connect_timeout=10) as conn:
            # 本人の承認待ち申請のみ更新。日時も同時に更新してCHECK制約を満たす。
            row = conn.execute(
                '''UPDATE leave_requests
                   SET status = 'WITHDRAWN',
                       withdrawn_at = CURRENT_TIMESTAMP,
                       updated_at = CURRENT_TIMESTAMP
                   WHERE request_id = %s
                     AND applicant_user_id = %s
                     AND status = 'PENDING'
                   RETURNING request_id''',
                (request_id, user_id),
            ).fetchone()

            if row is None:
                raise HTTPException(
                    status_code=409,
                    detail='申請が見つからないか、既に承認・却下・取り下げ済みです',
                )

            conn.execute(
                '''INSERT INTO leave_request_history
                   (request_id, actor_user_id, action, old_status, new_status)
                   VALUES (%s, %s, 'WITHDRAWN', 'PENDING', 'WITHDRAWN')''',
                (request_id, user_id),
            )
    except psycopg.Error as exc:
        logger.exception('休暇申請の取り下げDB更新エラー request_id=%s', request_id)
        raise HTTPException(status_code=503, detail='取り下げ処理のDB更新に失敗しました') from exc

    return RedirectResponse(url='/apply/my', status_code=303)
