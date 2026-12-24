"""承認者整備の一覧画面: 既存追加・削除 + デフォルト承認者設定。"""
import os
import secrets
from html import escape
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter,Request,HTTPException
from fastapi.responses import HTMLResponse
from app.core.database import connect
from app.routers.approver_maintenance import require_admin
router=APIRouter()
def h(v): return escape(str(v if v is not None else ''),quote=True)
def form_action(uid,op,label,csrf):
    return f'<form method="post" action="/apply/admin/approvers/{op}" onsubmit="return confirm(\'{h(label)}しますか？\')"><input type="hidden" name="user_id" value="{h(uid)}"><input type="hidden" name="csrf_token" value="{h(csrf)}"><button class="btn secondary">{h(label)}</button></form>'
@router.get('/apply/admin/approvers',response_class=HTMLResponse)
def admin_page(request:Request):
    require_admin(request)
    csrf=request.session.get('approver_maintenance_csrf')
    if not csrf:
        csrf=secrets.token_urlsafe(32);request.session['approver_maintenance_csrf']=csrf
    try:
        with connect(os.environ['DATABASE_URL'],row_factory=dict_row,connect_timeout=10) as conn:
            users=conn.execute('SELECT user_id,display_name FROM workflow_users ORDER BY display_name,user_id').fetchall()
            approvers=conn.execute('SELECT user_id,display_name,is_active FROM workflow_approvers ORDER BY display_name,user_id').fetchall()
            defaults=conn.execute('SELECT applicant_user_id,approver_user_id FROM workflow_default_approvers').fetchall()
    except psycopg.Error as exc: raise HTTPException(503,'マスターを取得できません') from exc
    active=[a for a in approvers if a['is_active']]
    active_ids={str(a['user_id']) for a in active}
    chosen={str(d['applicant_user_id']):str(d['approver_user_id']) for d in defaults}
    left=[]
    for u in users:
        uid=str(u['user_id']);current=chosen.get(uid,'')
        options='<option value="">未設定</option>'+''.join(f'<option value="{h(a["user_id"])}" {"selected" if str(a["user_id"])==current else ""}>{h(a["display_name"])}</option>' for a in active)
        default_form=f'<form class="default-form" method="post" action="/apply/admin/default-approver"><input type="hidden" name="applicant_user_id" value="{h(uid)}"><input type="hidden" name="csrf_token" value="{h(csrf)}"><label>デフォルト承認者<select name="approver_user_id">{options}</select></label><button class="btn secondary">保存</button></form>'
        button='<span class="muted">登録済み</span>' if uid in active_ids else form_action(uid,'add','追加',csrf)
        left.append(f'<li><strong>{h(u["display_name"])}</strong><small>{h(uid)}</small><div class="row">{button}{default_form}</div></li>')
    right=[]
    for a in approvers:
        uid=str(a['user_id']);on=a['is_active']
        right.append(f'<li><strong>{h(a["display_name"])}</strong><small>{h(uid)}</small><div class="row">{form_action(uid,"remove" if on else "add","削除" if on else "再追加",csrf)}</div></li>')
    html=f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>承認者整備</title><link rel="stylesheet" href="/static/style.css"><style>.columns{{display:grid;grid-template-columns:1.4fr 1fr;gap:16px}}.panel{{padding:18px;background:#fff;border:1px solid #dbe5f1;border-radius:14px}}.people{{list-style:none;padding:0}}.people li{{border-bottom:1px solid #e5e7eb;padding:12px 0}}.people small{{display:block;color:#64748b}}.row{{display:flex;flex-wrap:wrap;gap:12px;align-items:end;margin-top:8px}}.default-form{{display:flex;gap:8px;align-items:end;flex-wrap:wrap}}.default-form label{{font-size:.9rem}}.default-form select{{display:block;max-width:240px;padding:9px;border-radius:8px;border:1px solid #aab9c9}}.muted{{color:#64748b}}@media(max-width:720px){{.columns{{grid-template-columns:1fr}}}}</style></head><body><main class="page"><header class="header"><h1>承認者整備</h1></header><div class="columns"><section class="panel"><h2>申請者一覧</h2><ul class="people">{''.join(left)}</ul></section><section class="panel"><h2>承認者一覧</h2><ul class="people">{''.join(right)}</ul></section></div><div class="actions"><a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></main></body></html>'''
    return HTMLResponse(html,headers={'Cache-Control':'no-store'})
