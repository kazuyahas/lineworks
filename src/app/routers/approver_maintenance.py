"""管理者限定: 承認者の追加・無効化・再有効化。"""
import os
import secrets
from html import escape
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, HTTPException, Form
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()

def db():
    return psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row, connect_timeout=10)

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

@router.get('/apply/admin/approvers', response_class=HTMLResponse)
def maintenance(request: Request):
    require_admin(request)
    csrf = request.session.get('approver_maintenance_csrf')
    if not csrf:
        csrf = secrets.token_urlsafe(32)
        request.session['approver_maintenance_csrf'] = csrf
    try:
        with db() as conn:
            users = conn.execute('SELECT user_id,display_name FROM workflow_users ORDER BY display_name,user_id').fetchall()
            approvers = conn.execute('SELECT user_id,display_name,is_active FROM workflow_approvers ORDER BY display_name,user_id').fetchall()
    except psycopg.Error as exc:
        raise HTTPException(503,'利用者・承認者一覧を取得できません') from exc
    active = {str(row['user_id']) for row in approvers if row['is_active']}
    left=[]
    for row in users:
        uid=str(row['user_id'])
        button = '<span class="muted">登録済み</span>' if uid in active else action(uid,'add','追加',csrf)
        left.append(f'<li><span>{h(row["display_name"])}<small>{h(uid)}</small></span>{button}</li>')
    right=[]
    for row in approvers:
        uid=str(row['user_id'])
        button=action(uid,'remove','削除',csrf) if row['is_active'] else action(uid,'add','再追加',csrf)
        suffix='' if row['is_active'] else '（無効）'
        right.append(f'<li><span>{h(row["display_name"])}{suffix}<small>{h(uid)}</small></span>{button}</li>')
    html=f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>承認者整備</title><link rel="stylesheet" href="/static/style.css"><style>
    .columns{{display:grid;grid-template-columns:1fr 1fr;gap:18px}}.panel{{background:white;padding:18px;border-radius:14px;border:1px solid #dbe5f1;min-width:0}}.people{{list-style:none;padding:0;margin:0}}.people li{{display:flex;justify-content:space-between;align-items:center;gap:12px;border-bottom:1px solid #e5e7eb;padding:12px 0;overflow-wrap:anywhere}}.people small{{display:block;color:#64748b;font-size:.75rem}}.muted{{color:#64748b}}.people form{{flex-shrink:0}}@media(max-width:720px){{.columns{{grid-template-columns:1fr}}}}
    </style></head><body><main class="page"><header class="header"><h1>承認者整備</h1><p>管理者専用：申請者から承認者を追加・解除します。</p></header><div class="columns"><section class="panel"><h2>申請者一覧（{len(users)}人）</h2><ul class="people">{''.join(left)}</ul></section><section class="panel"><h2>承認者一覧（{len(approvers)}人）</h2><ul class="people">{''.join(right)}</ul></section></div><div class="actions"><a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></main></body></html>'''
    return HTMLResponse(html,headers={'Cache-Control':'no-store'})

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
