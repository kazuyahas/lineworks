"""休日出勤申請: 新規・編集・取り下げ。統合一覧への未対応フィルタ遷移を回避。"""
import os
import secrets
from datetime import date, datetime, time, timedelta
from html import escape
from zoneinfo import ZoneInfo
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from app.core.database import connect
from app.routers.self_approval_policy import validate_self_approver

router = APIRouter()
def h(value): return escape('' if value is None else str(value), quote=True)
def db(): return connect(os.environ['DATABASE_URL'], row_factory=dict_row)
def user(req): return str(req.session.get('user_id') or '')
def token(req):
    value=req.session.get('holidaywork_csrf')
    if not isinstance(value,str) or not value:
        value=secrets.token_urlsafe(32)
        req.session['holidaywork_csrf']=value
    return value
def check(req, csrf_token):
    expected=req.session.get('holidaywork_csrf')
    if not isinstance(expected,str) or not secrets.compare_digest(expected,csrf_token):
        raise HTTPException(403,'確認トークンが無効です')
def validate(deadline,workday,start,end,rest,sub,detail,reason):
    try:
        values=(date.fromisoformat(deadline),date.fromisoformat(workday),time.fromisoformat(start),time.fromisoformat(end),int(rest),date.fromisoformat(sub) if sub else None,detail.strip(),reason.strip())
    except (TypeError,ValueError): raise HTTPException(422,'日付・時刻の入力を確認してください')
    minutes=(datetime.combine(values[1],values[3])-datetime.combine(values[1],values[2])).total_seconds()/60
    if minutes<=0 or not 0<=values[4]<minutes or values[4]>1440:
        raise HTTPException(422,'勤務時刻または休憩時間が不正です')
    if not values[6] or not values[7] or len(values[6])>2000 or len(values[7])>2000:
        raise HTTPException(422,'業務内容・理由は1～2000文字で入力してください')
    return values
def form(req,row=None):
    editing=row is not None
    today=datetime.now(ZoneInfo('Asia/Tokyo')).date()
    def v(name,default=''):
        val=row.get(name,default) if editing else default
        return h(val.isoformat(timespec='minutes') if isinstance(val,time) else val)
    with db() as conn:
        approvers=conn.execute('SELECT user_id,display_name FROM workflow_approvers ORDER BY display_name').fetchall()
    options='<option value="">承認者を選択してください</option>'+''.join(f'<option value="{h(a["user_id"])}" {"selected" if editing and a["user_id"]==row["approver_user_id"] else ""}>{h(a["display_name"])}</option>' for a in approvers)
    def inp(label,name,kind='text',default='',required=True,extra=''):
        return f'<div class="field"><label for="{name}">{label}</label><input id="{name}" name="{name}" type="{kind}" value="{v(name,default)}" {"required" if required else ""} {extra}></div>'
    target=f'/apply/holidaywork/{row["request_id"]}/edit' if editing else '/apply/holidaywork/submit'
    title='休日出勤申請の編集' if editing else '休日出勤申請'
    body=f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="page"><header class="header"><h1>{title}</h1><p class="sub">必要事項を入力してください。</p></header><section class="card"><form method="post" action="{target}"><input type="hidden" name="csrf_token" value="{h(token(req))}"><div class="field"><label for="approver_id">承認者</label><select id="approver_id" name="approver_id" required>{options}</select></div>{inp('承認期限','approval_deadline','date',(today+timedelta(days=30)).isoformat())}{inp('休日出勤日','holiday_work_date','date',today.isoformat())}{inp('開始時刻','start_time','time')}{inp('終了時刻','end_time','time')}{inp('休憩時間（分）','break_minutes','number','0',True,'min="0" max="1440" step="1"')}{inp('振替休日（任意）','substitute_holiday','date','',False)}<div class="field"><label for="holiday_work_detail">休日出勤時の業務内容</label><textarea id="holiday_work_detail" name="holiday_work_detail" maxlength="2000" rows="3" required>{v('holiday_work_detail')}</textarea></div><div class="field"><label for="holiday_work_reason">休日出勤の理由</label><textarea id="holiday_work_reason" name="holiday_work_reason" maxlength="2000" rows="4" required>{v('holiday_work_reason')}</textarea></div><div class="actions"><button class="btn primary" type="submit">{'更新する' if editing else '申請する'}</button><a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></form></section></main></body></html>'''
    return HTMLResponse(body,headers={'Cache-Control':'no-store'})
def success(req,rid,action):
    if not user(req):return RedirectResponse('/auth/login',303)
    return HTMLResponse(f'<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/static/style.css"><title>休日出勤申請完了</title></head><body><main class="page"><header class="header"><h1>{h(action)}しました</h1></header><section class="card"><p>休日出勤申請番号：{rid}</p><p>申請内容を保存しました。</p><div class="actions"><a class="btn primary" href="/apply/holidaywork">新しく休日出勤申請する</a><a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></section></main></body></html>',headers={'Cache-Control':'no-store'})
@router.get('/apply/holidaywork',response_class=HTMLResponse)
def new(req:Request):
    if not user(req):return RedirectResponse('/auth/login',303)
    return form(req)
@router.post('/apply/holidaywork/submit')
def submit(req:Request,csrf_token:str=Form(...),approver_id:str=Form(...),approval_deadline:str=Form(...),holiday_work_date:str=Form(...),start_time:str=Form(...),end_time:str=Form(...),break_minutes:int=Form(0),substitute_holiday:str=Form(''),holiday_work_detail:str=Form(...),holiday_work_reason:str=Form(...)):
    uid=user(req)
    if not uid:raise HTTPException(401,'ログインしてください')
    check(req,csrf_token)
    values=validate(approval_deadline,holiday_work_date,start_time,end_time,break_minutes,substitute_holiday,holiday_work_detail,holiday_work_reason)
    with db() as conn:
        if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s',(approver_id,)).fetchone():raise HTTPException(422,'承認者が不正です')
        row=conn.execute('INSERT INTO holidaywork_requests(applicant_user_id,approver_user_id,approval_deadline,holiday_work_date,start_time,end_time,break_minutes,substitute_holiday,holiday_work_detail,holiday_work_reason) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING request_id',(uid,approver_id,*values)).fetchone()
        conn.execute("INSERT INTO holidaywork_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,'SUBMIT',NULL,'PENDING')",(row['request_id'],uid))
    return RedirectResponse(f'/apply/holidaywork/complete/{row["request_id"]}',303)
@router.get('/apply/holidaywork/complete/{request_id}',response_class=HTMLResponse)
def complete(req:Request,request_id:int):
    uid=user(req)
    if not uid:return RedirectResponse('/auth/login',303)
    with db() as conn:
        if not conn.execute('SELECT 1 FROM holidaywork_requests WHERE request_id=%s AND applicant_user_id=%s',(request_id,uid)).fetchone():raise HTTPException(404,'申請がありません')
    return success(req,request_id,'申請')
@router.get('/apply/holidaywork/{request_id}/edit',response_class=HTMLResponse)
def edit(req:Request,request_id:int):
    uid=user(req)
    if not uid:return RedirectResponse('/auth/login',303)
    with db() as conn:
        row=conn.execute("SELECT * FROM holidaywork_requests WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING'",(request_id,uid)).fetchone()
    if not row:raise HTTPException(404,'編集できる申請がありません')
    return form(req,row)
@router.post('/apply/holidaywork/{request_id}/edit')
def save(req:Request,request_id:int,csrf_token:str=Form(...),approver_id:str=Form(...),approval_deadline:str=Form(...),holiday_work_date:str=Form(...),start_time:str=Form(...),end_time:str=Form(...),break_minutes:int=Form(0),substitute_holiday:str=Form(''),holiday_work_detail:str=Form(...),holiday_work_reason:str=Form(...)):
    uid=user(req)
    if not uid:raise HTTPException(401,'ログインしてください')
    check(req,csrf_token)
    values=validate(approval_deadline,holiday_work_date,start_time,end_time,break_minutes,substitute_holiday,holiday_work_detail,holiday_work_reason)
    with db() as conn:
        editable=conn.execute("SELECT request_id FROM holidaywork_requests WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' FOR UPDATE",(request_id,uid)).fetchone()
        if not editable:raise HTTPException(409,'申請中の本人の届出のみ編集できます')
        validate_self_approver(conn,uid,approver_id)
        if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s',(approver_id,)).fetchone():raise HTTPException(422,'承認者が不正です')
        row=conn.execute("UPDATE holidaywork_requests SET approver_user_id=%s,approval_deadline=%s,holiday_work_date=%s,start_time=%s,end_time=%s,break_minutes=%s,substitute_holiday=%s,holiday_work_detail=%s,holiday_work_reason=%s,updated_at=CURRENT_TIMESTAMP WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' RETURNING request_id",(approver_id,*values,request_id,uid)).fetchone()
        if not row:raise HTTPException(409,'申請中の本人の届出のみ編集できます')
        conn.execute("INSERT INTO holidaywork_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,'EDIT','PENDING','PENDING')",(request_id,uid))
    return RedirectResponse(f'/apply/holidaywork/complete/{request_id}',303)
@router.post('/apply/holidaywork/{request_id}/withdraw')
def withdraw(req:Request,request_id:int,csrf_token:str=Form(...)):
    uid=user(req)
    if not uid:raise HTTPException(401,'ログインしてください')
    check(req,csrf_token)
    with db() as conn:
        row=conn.execute("UPDATE holidaywork_requests SET status='WITHDRAWN',withdrawn_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' RETURNING request_id",(request_id,uid)).fetchone()
        if not row:raise HTTPException(409,'取り下げ可能な申請がありません')
        conn.execute("INSERT INTO holidaywork_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,'WITHDRAW','PENDING','WITHDRAWN')",(request_id,uid))
    return RedirectResponse('/apply',303)
