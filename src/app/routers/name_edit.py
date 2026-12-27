"""氏名変更申請の編集: 本人かつPENDINGのみ。管理者の本人指定を許可。"""
import os
import secrets
from datetime import date
from html import escape
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, HTTPException, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from app.core.database import connect
from app.routers.self_approval_policy import validate_self_approver

router = APIRouter()
def h(x): return escape(str(x if x is not None else ''), quote=True)
def db(): return connect(os.environ['DATABASE_URL'], row_factory=dict_row)
def user_of(req): return req.session.get('user_id')
def csrf(req):
    token=req.session.get('name_edit_csrf')
    if not token:
        token=secrets.token_urlsafe(32)
        req.session['name_edit_csrf']=token
    return token

def page(body):
    return HTMLResponse('''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>氏名変更申請の編集</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="page"><header class="header"><span class="eyebrow">申請内容の変更</span><h1>氏名変更申請の編集</h1><p class="sub">内容を確認し、必要な項目を変更してください。</p></header><section class="card">'''+body+'</section></main></body></html>',headers={'Cache-Control':'no-store'})

@router.get('/apply/name-change/{request_id}/edit',response_class=HTMLResponse)
def edit_form(request:Request,request_id:int):
    user=user_of(request)
    if not user:return RedirectResponse('/auth/login',status_code=303)
    with db() as conn:
        row=conn.execute("SELECT * FROM name_change_requests WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING'",(request_id,user)).fetchone()
        if not row:raise HTTPException(404,'編集可能な申請がありません')
        approvers=conn.execute('SELECT user_id,display_name FROM workflow_approvers WHERE is_active=TRUE ORDER BY display_name').fetchall()
    # 候補には本人も表示する。登録時の権限はPOST側で必ず検証。
    opts='<option value="">選択してください</option>'+''.join(
        f'<option value="{h(a["user_id"])}" {"selected" if a["user_id"]==row["approver_user_id"] else ""}>{h(a["display_name"])}</option>'
        for a in approvers)
    def inp(label,key,typ='text'):
        return f'<div class="field"><label for="{key}">{label}</label><input id="{key}" type="{typ}" name="{key}" value="{h(row[key])}" required></div>'
    body=(f'<form method="post" action="/apply/name-change/{request_id}/edit"><input type="hidden" name="csrf_token" value="{h(csrf(request))}">'
          f'<div class="field"><label for="approver_id">承認者</label><select id="approver_id" name="approver_id" required>{opts}</select></div>'
          +inp('承認期限','approval_deadline','date')+inp('氏名変更日','change_date','date')
          +inp('変更前氏名','old_name')+inp('変更後氏名','new_name')
          +f'<div class="field"><label for="reason">変更理由</label><textarea id="reason" name="reason" rows="4" maxlength="2000">{h(row["reason"])}</textarea></div>'
          +'<div class="actions"><button class="btn primary" type="submit">更新する</button><a class="btn secondary" href="/apply/my">申請一覧へ戻る</a></div></form>')
    return page(body)

@router.post('/apply/name-change/{request_id}/edit')
def edit_save(request:Request,request_id:int,csrf_token:str=Form(...),approver_id:str=Form(...),approval_deadline:str=Form(...),change_date:str=Form(...),old_name:str=Form(...),new_name:str=Form(...),reason:str=Form('')):
    user=user_of(request)
    if not user:raise HTTPException(401,'ログインが必要です')
    expected=request.session.get('name_edit_csrf')
    if not isinstance(expected,str) or not secrets.compare_digest(expected,csrf_token):raise HTTPException(403,'CSRFトークンが無効です')
    if not old_name.strip() or not new_name.strip() or max(len(old_name),len(new_name))>200 or len(reason)>2000:raise HTTPException(422,'入力内容を確認してください')
    try:
        deadline=date.fromisoformat(approval_deadline)
        changed=date.fromisoformat(change_date)
    except ValueError:raise HTTPException(422,'日付が不正です')
    with db() as conn:
        validate_self_approver(conn,str(user),approver_id)
        found=conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s AND is_active=TRUE',(approver_id,)).fetchone()
        if not found:raise HTTPException(422,'承認者が不正です')
        result=conn.execute('''UPDATE name_change_requests SET approver_user_id=%s,approval_deadline=%s,change_date=%s,old_name=%s,new_name=%s,reason=%s,updated_at=CURRENT_TIMESTAMP WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' RETURNING request_id''',(approver_id,deadline,changed,old_name.strip(),new_name.strip(),reason.strip(),request_id,user)).fetchone()
        if not result:raise HTTPException(409,'編集できない申請です')
    return RedirectResponse('/apply/my',status_code=303)
