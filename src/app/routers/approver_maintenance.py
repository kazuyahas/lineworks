"""管理者限定: 承認者の追加・無効化・再有効化。"""
import os
import secrets
from html import escape
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, HTTPException, Form
from fastapi.responses import RedirectResponse
from app.core.database import connect

router = APIRouter()

def db():
    return connect(os.environ['DATABASE_URL'], row_factory=dict_row, connect_timeout=10)

def is_admin(user_id):
    if not user_id: return False
    try:
        with db() as conn:
            return conn.execute('SELECT 1 FROM workflow_admins WHERE user_id=%s', (str(user_id),)).fetchone() is not None
    except psycopg.Error as exc:
        raise HTTPException(503, '管理者情報を取得できません') from exc

def require_admin(request):
    uid = request.session.get('user_id')
    if not uid: raise HTTPException(401, 'ログインが必要です')
    if not is_admin(uid): raise HTTPException(403, '管理者のみ利用できます')
    return str(uid)

def h(value): return escape(str(value if value is not None else ''), quote=True)

def action(uid, operation, label, csrf):
    return (f'<form method="post" action="/apply/admin/approvers/{operation}" '
            f'onsubmit="return confirm(\'{h(label)}しますか？\')">'
            f'<input type="hidden" name="user_id" value="{h(uid)}">'
            f'<input type="hidden" name="csrf_token" value="{h(csrf)}">'
            f'<button class="btn secondary" type="submit">{h(label)}</button></form>')

@router.post('/apply/admin/approvers/{operation}')
def change(request:Request, operation:str, user_id:str=Form(...), csrf_token:str=Form(...)):
    require_admin(request)
    saved=request.session.get('approver_maintenance_csrf')
    if not saved or not secrets.compare_digest(saved,csrf_token):
        raise HTTPException(403,'CSRFトークンが不正です')
    if operation not in ('add','remove'): raise HTTPException(404,'操作が不正です')
    if not user_id or len(user_id)>255: raise HTTPException(422,'ユーザーIDが不正です')
    try:
        with db() as conn:
            if operation=='add':
                row=conn.execute('SELECT display_name FROM workflow_users WHERE user_id=%s',(user_id,)).fetchone()
                if not row: raise HTTPException(404,'申請者が見つかりません')
                conn.execute('''INSERT INTO workflow_approvers(user_id,display_name,is_active,sort_order)
                    VALUES (%s,%s,TRUE,0)
                    ON CONFLICT(user_id) DO UPDATE SET display_name=EXCLUDED.display_name,is_active=TRUE''',
                    (user_id,row['display_name']))
            else:
                changed=conn.execute('UPDATE workflow_approvers SET is_active=FALSE WHERE user_id=%s AND is_active=TRUE RETURNING user_id',(user_id,)).fetchone()
                if not changed: raise HTTPException(404,'有効な承認者が見つかりません')
    except psycopg.Error as exc:
        raise HTTPException(503,'承認者マスターの更新に失敗しました') from exc
    return RedirectResponse('/apply/admin/approvers',status_code=303)
