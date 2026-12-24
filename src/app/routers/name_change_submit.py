"""氏名変更申請のフォームと登録。既存のapply.pyを変更しない独立ルーター。"""
import os
import secrets
from datetime import date
from calendar import monthrange
from html import escape
from zoneinfo import ZoneInfo
from datetime import datetime
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, Form, HTTPException
from app.core.database import connect as database_connect
from app.routers.self_approval_policy import validate_self_approver
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()

def h(v):
    return escape(str(v if v is not None else ''), quote=True)

def connect():
    url = os.getenv('DATABASE_URL')
    if not url:
        raise HTTPException(503,'DATABASE_URLが未設定です')
    return database_connect(url,row_factory=dict_row,connect_timeout=10)

def user_id(request):
    u=request.session.get('user_id')
    return u if isinstance(u,str) and u else None

def plus_months(d,n):
    y=d.year+(d.month-1+n)//12
    m=(d.month-1+n)%12+1
    return date(y,m,min(d.day,monthrange(y,m)[1]))

@router.get('/apply/name-change',response_class=HTMLResponse)
def name_form(request:Request):
    user=user_id(request)
    if not user:
        return RedirectResponse('/auth/login',status_code=303)
    token=request.session.get('name_change_csrf')
    if not isinstance(token,str):
        token=secrets.token_urlsafe(32)
        request.session['name_change_csrf']=token
    try:
        with connect() as conn:
            approvers=conn.execute('SELECT user_id, display_name FROM workflow_approvers ORDER BY display_name').fetchall()
            current=conn.execute('SELECT display_name FROM workflow_users WHERE user_id=%s',(user,)).fetchone()
    except psycopg.Error as exc:
        raise HTTPException(503,'申請画面の情報取得に失敗しました') from exc
    opts=''.join(f'<option value="{h(a["user_id"])}">{h(a["display_name"])}</option>' for a in approvers)
    today=datetime.now(ZoneInfo('Asia/Tokyo')).date()
    html=f'''<!doctype html><html lang="ja"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>氏名変更申請</title>
    <link rel="stylesheet" href="/static/style.css"><style>
    .form-card{{max-width:720px;margin:20px auto;padding:20px;background:white;border:1px solid #dbe5f1;border-radius:14px}}
    .form-card label{{display:block;font-weight:700;margin:14px 0}}
    .form-card input,.form-card select,.form-card textarea{{display:block;width:100%;box-sizing:border-box;margin-top:7px;padding:11px;border:1px solid #aab9c9;border-radius:9px;font:inherit}}
    .form-card textarea{{min-height:85px}}
    </style></head><body><main class="page"><header class="header"><div class="eyebrow">NAME CHANGE REQUEST</div><h1>氏名変更申請</h1></header>
    <section class="form-card"><form method="post" action="/apply/name-change/submit">
    <input type="hidden" name="csrf_token" value="{h(token)}">
    <label>承認者<select name="approver_id" required><option value="">選択してください</option>{opts}</select></label>
    <label>承認期限<input type="date" name="approval_deadline" value="{plus_months(today,3)}" required></label>
    <label>氏名変更日<input type="date" name="change_date" value="{today}" required></label>
    <label>変更前の氏名<input name="old_name" maxlength="200" value="{h(current['display_name'] if current else '')}" required></label>
    <label>変更後の氏名<input name="new_name" maxlength="200" required></label>
    <label>変更理由<textarea name="reason" maxlength="2000"></textarea></label>
    <div class="actions"><button class="btn primary" type="submit">申請する</button>
    <a class="btn secondary" href="/apply">申請メニューに戻る</a></div>
    </form></section></main></body></html>'''
    return HTMLResponse(html,headers={'Cache-Control':'no-store'})

@router.post('/apply/name-change/submit')
def submit(request:Request, csrf_token:str=Form(...), approver_id:str=Form(...),
           approval_deadline:date=Form(...), change_date:date=Form(...),
           old_name:str=Form(...),new_name:str=Form(...),reason:str=Form('')):
    user=user_id(request)
    if not user:
        raise HTTPException(401,'ログインが必要です')
    expected=request.session.get('name_change_csrf')
    if not isinstance(expected,str) or not secrets.compare_digest(expected,csrf_token):
        raise HTTPException(403,'確認トークンが無効です。申請画面を開き直してください')
    old_name=old_name.strip();new_name=new_name.strip();reason=reason.strip()
    if not old_name or not new_name or len(old_name)>200 or len(new_name)>200 or len(reason)>2000:
        raise HTTPException(422,'氏名・理由の入力内容を確認してください')
    try:
        with connect() as conn:
            validate_self_approver(conn,user,approver_id)
            if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s',(approver_id,)).fetchone():
                raise HTTPException(422,'承認者が見つかりません')
            row=conn.execute('''INSERT INTO name_change_requests
                (applicant_user_id,approver_user_id,approval_deadline,change_date,old_name,new_name,reason,status)
                VALUES (%s,%s,%s,%s,%s,%s,%s,'PENDING') RETURNING request_id''',
                (user,approver_id,approval_deadline,change_date,old_name,new_name,reason)).fetchone()
            conn.execute('''INSERT INTO name_change_request_history
                (request_id,actor_user_id,action,old_status,new_status)
                VALUES (%s,%s,'APPLIED',NULL,'PENDING')''',(row['request_id'],user))
    except psycopg.Error as exc:
        raise HTTPException(503,'氏名変更申請の登録に失敗しました') from exc
    return RedirectResponse('/apply/name-change/complete',status_code=303)

@router.get('/apply/name-change/complete',response_class=HTMLResponse)
def complete(request:Request):
    if not user_id(request):
        return RedirectResponse('/auth/login',status_code=303)
    return HTMLResponse('''<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>登録完了</title><link rel="stylesheet" href="/static/style.css"><main class="page"><section class="card"><h1>氏名変更申請を登録しました</h1><p>承認待ちとして保存しました。</p><a class="btn primary" href="/apply">申請メニューへ戻る</a></section></main></html>''',headers={'Cache-Control':'no-store'})
