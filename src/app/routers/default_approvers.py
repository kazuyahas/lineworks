"""申請者ごとのデフォルト承認者取得・管理者更新。"""
import os
import secrets
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, Form, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse
from app.core.database import connect as database_connect
from app.routers.approver_maintenance import require_admin
router=APIRouter()

def connect(): return database_connect(os.environ['DATABASE_URL'],row_factory=dict_row,connect_timeout=10)

@router.get('/api/default-approver')
def get_default(request:Request):
    uid=request.session.get('user_id')
    if not uid: raise HTTPException(401,'ログインが必要です')
    try:
        with connect() as conn:
            row=conn.execute('''SELECT d.approver_user_id FROM workflow_default_approvers d
                JOIN workflow_approvers a ON a.user_id=d.approver_user_id AND a.is_active=TRUE
                WHERE d.applicant_user_id=%s''',(str(uid),)).fetchone()
    except psycopg.Error as exc: raise HTTPException(503,'デフォルト承認者を取得できません') from exc
    return JSONResponse({'approver_user_id':row['approver_user_id'] if row else None},headers={'Cache-Control':'no-store'})

@router.post('/apply/admin/default-approver')
def set_default(request:Request,applicant_user_id:str=Form(...),approver_user_id:str=Form(''),csrf_token:str=Form(...)):
    require_admin(request)
    saved=request.session.get('approver_maintenance_csrf')
    if not saved or not secrets.compare_digest(saved,csrf_token): raise HTTPException(403,'CSRFトークンが不正です')
    try:
        with connect() as conn:
            if not conn.execute('SELECT 1 FROM workflow_users WHERE user_id=%s',(applicant_user_id,)).fetchone(): raise HTTPException(404,'申請者が見つかりません')
            if approver_user_id:
                if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s AND is_active=TRUE',(approver_user_id,)).fetchone(): raise HTTPException(422,'有効な承認者を選択してください')
                conn.execute('''INSERT INTO workflow_default_approvers(applicant_user_id,approver_user_id)
                    VALUES(%s,%s) ON CONFLICT(applicant_user_id) DO UPDATE
                    SET approver_user_id=EXCLUDED.approver_user_id,updated_at=NOW()''',(applicant_user_id,approver_user_id))
            else:
                conn.execute('DELETE FROM workflow_default_approvers WHERE applicant_user_id=%s',(applicant_user_id,))
    except psycopg.Error as exc: raise HTTPException(503,'デフォルト承認者の保存に失敗しました') from exc
    return RedirectResponse('/apply/admin/approvers',status_code=303)
