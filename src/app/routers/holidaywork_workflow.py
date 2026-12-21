"""Holiday work application, edit and withdrawal; approvals use application_approvals.py."""
import os
import secrets
from datetime import date, datetime, time, timedelta
from html import escape
from zoneinfo import ZoneInfo
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()
def h(v): return escape('' if v is None else str(v), quote=True)
def db(): return psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row)
def uid(req): return str(req.session.get('user_id') or '')
def csrf(req):
    token = req.session.get('holidaywork_csrf')
    if not isinstance(token, str) or not token:
        token = secrets.token_urlsafe(32)
        req.session['holidaywork_csrf'] = token
    return token
def verify(req, token):
    expected = req.session.get('holidaywork_csrf')
    if not isinstance(expected,str) or not secrets.compare_digest(expected,token):
        raise HTTPException(403,'確認トークンが無効です')
def parsed(approval_deadline, holiday_work_date, start_time, end_time, break_minutes, substitute_holiday, detail, reason):
    try:
        deadline=date.fromisoformat(approval_deadline)
        work=date.fromisoformat(holiday_work_date)
        start=time.fromisoformat(start_time)
        end=time.fromisoformat(end_time)
        sub=date.fromisoformat(substitute_holiday) if substitute_holiday else None
        minutes=int(break_minutes)
    except (ValueError,TypeError): raise HTTPException(422,'日付・時刻・休憩時間を確認してください')
    span=(datetime.combine(work,end)-datetime.combine(work,start)).total_seconds()/60
    if span<=0 or minutes<0 or minutes>=span or minutes>1440:
        raise HTTPException(422,'終了時刻は開始時刻より後にし、休憩時間を確認してください')
    if not detail.strip() or not reason.strip() or len(detail)>2000 or len(reason)>2000:
        raise HTTPException(422,'業務内容・理由は1～2000文字で入力してください')
    return deadline,work,start,end,minutes,sub,detail.strip(),reason.strip()
def form_page(req, record=None):
    editing=record is not None
    today=datetime.now(ZoneInfo('Asia/Tokyo')).date()
    default_deadline=today+timedelta(days=30)
    def val(k,default=''):
        value=record.get(k,default) if editing else default
        return h(value.isoformat(timespec='minutes') if isinstance(value,time) else value)
    with db() as conn:
        approvers=conn.execute('SELECT user_id,display_name FROM workflow_approvers ORDER BY display_name').fetchall()
    opts='<option value="">承認者を選択してください</option>'+''.join(
        f'<option value="{h(a["user_id"])}" {"selected" if editing and a["user_id"]==record["approver_user_id"] else ""}>{h(a["display_name"])}</option>' for a in approvers)
    def field(label,name,typ='text',required=True,extra=''):
        return f'<div class="field"><label for="{name}">{label}</label><input id="{name}" name="{name}" type="{typ}" value="{val(name)}" {"required" if required else ""} {extra}></div>'
    deadline=val('approval_deadline',default_deadline.isoformat())
    work=val('holiday_work_date',today.isoformat())
    target=f'/apply/holidaywork/{record["request_id"]}/edit' if editing else '/apply/holidaywork/submit'
    title='休日出勤申請の編集' if editing else '休日出勤申請'
    body=f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title><link rel="stylesheet" href="/static/style.css"></head><body><main class="page"><header class="header"><div class="eyebrow">APPLICATION FORM</div><h1>{title}</h1><p class="sub">必要事項を入力してください。</p></header><section class="card"><form method="post" action="{target}"><input type="hidden" name="csrf_token" value="{h(csrf(req))}"><div class="field"><label for="approver_id">承認者</label><select id="approver_id" name="approver_id" required>{opts}</select></div><div class="field"><label for="approval_deadline">承認期限</label><input id="approval_deadline" name="approval_deadline" type="date" value="{deadline}" required></div><div class="field"><label for="holiday_work_date">休日出勤日</label><input id="holiday_work_date" name="holiday_work_date" type="date" value="{work}" required></div>{field('開始時刻','start_time','time',True)}{field('終了時刻','end_time','time',True)}{field('休憩時間（分）','break_minutes','number',True,'min="0" max="1440" step="1"')}{field('振替休日（任意）','substitute_holiday','date',False)}<div class="field"><label for="holiday_work_detail">休日出勤時の業務内容</label><textarea id="holiday_work_detail" name="holiday_work_detail" rows="3" maxlength="2000" required>{val('holiday_work_detail')}</textarea></div><div class="field"><label for="holiday_work_reason">休日出勤の理由</label><textarea id="holiday_work_reason" name="holiday_work_reason" rows="4" maxlength="2000" required>{val('holiday_work_reason')}</textarea></div><div class="actions"><button class="btn primary" type="submit">{'更新する' if editing else '申請する'}</button><a class="btn secondary" href="/apply/my">申請一覧へ戻る</a><a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></form></section></main></body></html>'''
    return HTMLResponse(body,headers={'Cache-Control':'no-store'})
@router.get('/apply/holidaywork',response_class=HTMLResponse)
def new(req:Request):
    if not uid(req):return RedirectResponse('/auth/login',303)
    return form_page(req)
@router.post('/apply/holidaywork/submit')
def submit(req:Request,csrf_token:str=Form(...),approver_id:str=Form(...),approval_deadline:str=Form(...),holiday_work_date:str=Form(...),start_time:str=Form(...),end_time:str=Form(...),break_minutes:int=Form(0),substitute_holiday:str=Form(''),holiday_work_detail:str=Form(...),holiday_work_reason:str=Form(...)):
    user=uid(req)
    if not user:raise HTTPException(401,'ログインしてください')
    verify(req,csrf_token)
    data=parsed(approval_deadline,holiday_work_date,start_time,end_time,break_minutes,substitute_holiday,holiday_work_detail,holiday_work_reason)
    with db() as conn:
        if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s',(approver_id,)).fetchone():raise HTTPException(422,'承認者が不正です')
        row=conn.execute('''INSERT INTO holidaywork_requests(applicant_user_id,approver_user_id,approval_deadline,holiday_work_date,start_time,end_time,break_minutes,substitute_holiday,holiday_work_detail,holiday_work_reason) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING request_id''',(user,approver_id,*data)).fetchone()
        conn.execute("INSERT INTO holidaywork_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,'SUBMIT',NULL,'PENDING')",(row['request_id'],user))
    return RedirectResponse('/apply/my?kind=holidaywork',303)
@router.get('/apply/holidaywork/{request_id}/edit',response_class=HTMLResponse)
def edit(req:Request,request_id:int):
    user=uid(req)
    if not user:return RedirectResponse('/auth/login',303)
    with db() as conn:
        row=conn.execute("SELECT * FROM holidaywork_requests WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING'",(request_id,user)).fetchone()
    if not row:raise HTTPException(404,'編集可能な申請がありません')
    return form_page(req,row)
@router.post('/apply/holidaywork/{request_id}/edit')
def save(req:Request,request_id:int,csrf_token:str=Form(...),approver_id:str=Form(...),approval_deadline:str=Form(...),holiday_work_date:str=Form(...),start_time:str=Form(...),end_time:str=Form(...),break_minutes:int=Form(0),substitute_holiday:str=Form(''),holiday_work_detail:str=Form(...),holiday_work_reason:str=Form(...)):
    user=uid(req)
    if not user:raise HTTPException(401,'ログインしてください')
    verify(req,csrf_token)
    data=parsed(approval_deadline,holiday_work_date,start_time,end_time,break_minutes,substitute_holiday,holiday_work_detail,holiday_work_reason)
    with db() as conn:
        if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s',(approver_id,)).fetchone():raise HTTPException(422,'承認者が不正です')
        row=conn.execute('''UPDATE holidaywork_requests SET approver_user_id=%s,approval_deadline=%s,holiday_work_date=%s,start_time=%s,end_time=%s,break_minutes=%s,substitute_holiday=%s,holiday_work_detail=%s,holiday_work_reason=%s,updated_at=CURRENT_TIMESTAMP WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' RETURNING request_id''',(approver_id,*data,request_id,user)).fetchone()
        if not row:raise HTTPException(409,'申請中の本人の届出のみ編集できます')
        conn.execute("INSERT INTO holidaywork_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,'EDIT','PENDING','PENDING')",(request_id,user))
    return RedirectResponse('/apply/my?kind=holidaywork',303)
@router.post('/apply/holidaywork/{request_id}/withdraw')
def withdraw(req:Request,request_id:int,csrf_token:str=Form(...)):
    user=uid(req)
    if not user:raise HTTPException(401,'ログインしてください')
    verify(req,csrf_token)
    with db() as conn:
        row=conn.execute("UPDATE holidaywork_requests SET status='WITHDRAWN',withdrawn_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' RETURNING request_id",(request_id,user)).fetchone()
        if not row:raise HTTPException(409,'取り下げ可能な申請がありません')
        conn.execute("INSERT INTO holidaywork_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,'WITHDRAW','PENDING','WITHDRAWN')",(request_id,user))
    return RedirectResponse('/apply/my?kind=holidaywork',303)
