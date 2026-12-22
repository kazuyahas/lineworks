"""有効な承認者一覧。本人を除外しない。"""
import os
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse
from app.core.database import connect
router=APIRouter()
@router.get('/api/approvers')
def get_approvers(request:Request):
    if not request.session.get('user_id'): raise HTTPException(401,'ログインが必要です')
    try:
        with connect(os.environ['DATABASE_URL'],row_factory=dict_row,connect_timeout=10) as conn:
            rows=conn.execute('SELECT user_id,display_name FROM workflow_approvers WHERE is_active=TRUE ORDER BY sort_order,display_name').fetchall()
    except psycopg.Error as exc: raise HTTPException(503,'承認者一覧を取得できません') from exc
    return JSONResponse(rows,headers={'Cache-Control':'no-store'})
