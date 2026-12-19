import os
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

router = APIRouter()

@router.get('/api/approvers')
def get_approvers(request: Request):
    user_id = request.session.get('user_id')
    if not user_id:
        raise HTTPException(status_code=401, detail='ログインが必要です')
    if not os.getenv('DATABASE_URL'):
        raise HTTPException(status_code=503, detail='DB接続設定がありません')
    try:
        with psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row, connect_timeout=10) as conn:
            rows = conn.execute('''SELECT user_id, display_name
                FROM workflow_approvers
                WHERE is_active = TRUE AND user_id <> %s
                ORDER BY sort_order, display_name''', (user_id,)).fetchall()
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail='承認者一覧を取得できません') from exc
    return JSONResponse(rows, headers={'Cache-Control': 'no-store'})
