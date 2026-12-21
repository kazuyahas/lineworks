"""遅刻・早退届: 登録、本人一覧、編集、取り下げ、承認者一覧、承認・却下。"""
import os
import secrets
from datetime import date, datetime, time, timedelta
from html import escape
from urllib.parse import quote
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()
TYPES = {'late': '遅刻届', 'early': '早退届'}
STATUS = {'PENDING': '申請中', 'APPROVED': '承認済み', 'REJECTED': '却下', 'WITHDRAWN': '取り下げ'}

def h(value):
    return escape(str(value if value is not None else ''), quote=True)

def db():
    url = os.getenv('DATABASE_URL')
    if not url:
        raise HTTPException(503, 'DATABASE_URLが未設定です')
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=10)

def uid(request):
    user_id = request.session.get('user_id')
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(401, 'ログインしてください')
    return user_id

def csrf(request):
    if not request.session.get('late_early_csrf'):
        request.session['late_early_csrf'] = secrets.token_urlsafe(32)
    return request.session['late_early_csrf']

def check_csrf(request, form):
    expected = request.session.get('late_early_csrf')
    supplied = str(form.get('csrf', ''))
    if not isinstance(expected, str) or not secrets.compare_digest(expected, supplied):
        raise HTTPException(403, 'CSRF検証に失敗しました')

def page(title, body):
    return HTMLResponse(f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{h(title)}</title>
<style>body{{font-family:system-ui,sans-serif;background:#f4f7fb;color:#22334a;margin:0}}main{{max-width:880px;margin:28px auto;padding:16px}}section{{background:white;padding:24px;border-radius:14px;box-shadow:0 2px 10px #dce3ee;margin:14px 0}}label{{display:block;margin:12px 0;font-weight:600}}input,select,textarea{{box-sizing:border-box;width:100%;padding:11px;border:1px solid #aab9c9;border-radius:8px;font:inherit}}button,.btn{{display:inline-block;background:#1768b5;color:white;border:0;border-radius:8px;padding:10px 18px;text-decoration:none;cursor:pointer;margin:6px 6px 6px 0}}.secondary{{background:#526579}}.danger{{background:#aa3242}}.grid{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}.muted{{color:#66788a}}@media(max-width:650px){{.grid{{grid-template-columns:1fr}}}}</style></head><body><main><h1>{h(title)}</h1>{body}</main></body></html>''', headers={'Cache-Control':'no-store','Pragma':'no-cache'})

def val(form, name, limit=500):
    v = str(form.get(name, '')).strip()
    if not v or len(v) > limit:
        raise HTTPException(422, f'{name}を確認してください')
    return v

def values(form):
    kind = val(form, 'request_type', 10)
    if kind not in TYPES:
        raise HTTPException(422, '申請種類が不正です')
    try:
        target = date.fromisoformat(val(form, 'target_date', 10))
        deadline = date.fromisoformat(val(form, 'approval_deadline', 10))
        scheduled = time.fromisoformat(val(form, 'scheduled_time', 5))
        actual = time.fromisoformat(val(form, 'actual_time', 5))
    except ValueError:
        raise HTTPException(422, '日付または時刻が不正です')
    if (kind == 'late' and actual <= scheduled) or (kind == 'early' and actual >= scheduled):
        raise HTTPException(422, '遅刻・早退の時刻の前後関係を確認してください')
    return (val(form, 'approver_user_id', 200), deadline, target, kind, scheduled, actual, val(form, 'reason', 1000))

def form_page(request, record=None):
    uid(request)
    with db() as conn:
        approvers = conn.execute('SELECT user_id,display_name FROM workflow_approvers ORDER BY display_name').fetchall()
    record = record or {}
    def field(key, default=''):
        v = record.get(key, default)
        return v.isoformat(timespec='minutes') if isinstance(v, time) else h(v)
    options = ''.join(f'<option value="{h(a["user_id"])}" {"selected" if record.get("approver_user_id")==a["user_id"] else ""}>{h(a["display_name"])}</option>' for a in approvers)
    if not options:
        raise HTTPException(503, '承認者が登録されていません')
    editing = bool(record.get('request_id'))
    action = f'/apply/late-early/{record["request_id"]}/edit' if editing else '/apply/late-early/submit'
    today = date.today()
    deadline = today + timedelta(days=90)
    body = f'''<section><form method="post" action="{action}"><input type="hidden" name="csrf" value="{h(csrf(request))}">
<label>申請種類<select name="request_type" required>{''.join(f'<option value="{k}" {"selected" if record.get("request_type", "late")==k else ""}>{v}</option>' for k,v in TYPES.items())}</select></label>
<label>承認者<select name="approver_user_id" required><option value="">選択してください</option>{options}</select></label>
<div class="grid"><label>対象日<input type="date" name="target_date" value="{field('target_date',today.isoformat())}" required></label><label>承認期限<input type="date" name="approval_deadline" value="{field('approval_deadline',deadline.isoformat())}" required></label></div>
<div class="grid"><label>所定時刻（遅刻は始業、早退は終業）<input type="time" name="scheduled_time" value="{field('scheduled_time','09:00')}" required></label><label>実際の時刻（遅刻は出勤、早退は退勤）<input type="time" name="actual_time" value="{field('actual_time','09:30')}" required></label></div>
<label>理由<textarea name="reason" rows="4" maxlength="1000" required>{field('reason')}</textarea></label>
<button type="submit">{'更新する' if editing else '申請する'}</button><a class="btn secondary" href="/apply/late-early/my">自分の届出一覧</a><a class="btn secondary" href="/apply">申請TOPへ</a></form></section>'''
    return page('遅刻・早退届' + ('（編集）' if editing else ''), body)

@router.get('/apply/late-early/new')
def new(request: Request):
    return form_page(request)

@router.post('/apply/late-early/submit')
async def submit(request: Request):
    user = uid(request)
    form = await request.form()
    check_csrf(request, form)
    data = values(form)
    with db() as conn:
        if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s', (data[0],)).fetchone():
            raise HTTPException(422, '承認者が不正です')
        rid = conn.execute('''INSERT INTO late_early_requests(applicant_user_id,approver_user_id,approval_deadline,target_date,request_type,scheduled_time,actual_time,reason) VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING request_id''', (user,*data)).fetchone()['request_id']
        conn.execute("INSERT INTO late_early_request_history(request_id,actor_user_id,action,new_status) VALUES(%s,%s,'CREATE','PENDING')",(rid,user))
    return RedirectResponse(f'/apply/late-early/complete?request_id={rid}',status_code=303)

@router.get('/apply/late-early/complete')
def complete(request: Request, request_id: int):
    user = uid(request)
    with db() as conn:
        row = conn.execute('SELECT request_type FROM late_early_requests WHERE request_id=%s AND applicant_user_id=%s',(request_id,user)).fetchone()
    if not row: raise HTTPException(404,'届出が見つかりません')
    return page('申請完了',f'<section><p>{TYPES[row["request_type"]]}を受け付けました。申請番号：{request_id}</p><a class="btn" href="/apply/late-early/my">自分の届出一覧へ</a><a class="btn secondary" href="/apply">申請TOPへ</a></section>')

def cards(request, rows, approver=False):
    out = ''
    for r in rows:
        status = STATUS.get(r['status'],r['status'])
        person = f'<p>申請者：{h(r.get("applicant_name") or r["applicant_user_id"])}</p>' if approver else ''
        actions = ''
        if r['status']=='PENDING':
            if approver and r['approver_user_id']==uid(request):
                actions = f'''<form method="post" action="/apply/late-early/{r['request_id']}/decision"><input type="hidden" name="csrf" value="{h(csrf(request))}"><label>承認・却下コメント<textarea name="comment" maxlength="1000"></textarea></label><button name="decision" value="APPROVED">承認</button><button class="danger" name="decision" value="REJECTED">却下</button></form>'''
            elif not approver:
                actions = f'''<a class="btn" href="/apply/late-early/{r['request_id']}/edit">編集</a><form method="post" action="/apply/late-early/{r['request_id']}/withdraw" style="display:inline"><input type="hidden" name="csrf" value="{h(csrf(request))}"><button class="danger" type="submit">取り下げ</button></form>'''
        out += f'''<section><h2>{TYPES.get(r['request_type'],r['request_type'])}　#{r['request_id']}　{status}</h2>{person}<p>対象日：{r['target_date']}　所定時刻：{str(r['scheduled_time'])[:5]}　実際の時刻：{str(r['actual_time'])[:5]}</p><p>理由：{h(r['reason'])}</p><p>承認者：{h(r.get('approver_name') or r['approver_user_id'])}</p><p class="muted">申請日時：{r['applied_at'].strftime('%Y-%m-%d %H:%M')}</p>{actions}</section>'''
    return out or '<section>該当する届出はありません。</section>'

@router.get('/apply/late-early/my')
def mine(request: Request):
    user = uid(request)
    with db() as conn:
        rows = conn.execute('''SELECT r.*,a.display_name AS approver_name FROM late_early_requests r LEFT JOIN workflow_approvers a ON a.user_id=r.approver_user_id WHERE r.applicant_user_id=%s ORDER BY r.applied_at DESC LIMIT 100''',(user,)).fetchall()
    return page('自分の遅刻・早退届',f'<a class="btn" href="/apply/late-early/new">新規申請</a><a class="btn secondary" href="/apply">申請TOPへ</a>'+cards(request,rows))

@router.get('/apply/late-early/{request_id}/edit')
def edit(request: Request, request_id: int):
    user = uid(request)
    with db() as conn:
        row = conn.execute("SELECT * FROM late_early_requests WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING'",(request_id,user)).fetchone()
    if not row: raise HTTPException(404,'編集できる届出がありません')
    return form_page(request,row)

@router.post('/apply/late-early/{request_id}/edit')
async def save(request: Request, request_id: int):
    user = uid(request)
    form = await request.form()
    check_csrf(request,form)
    data = values(form)
    with db() as conn:
        if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s',(data[0],)).fetchone():
            raise HTTPException(422,'承認者が不正です')
        result = conn.execute('''UPDATE late_early_requests SET approver_user_id=%s,approval_deadline=%s,target_date=%s,request_type=%s,scheduled_time=%s,actual_time=%s,reason=%s,updated_at=now() WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' RETURNING request_id''',(*data,request_id,user)).fetchone()
        if not result: raise HTTPException(409,'申請中のみ編集できます')
        conn.execute("INSERT INTO late_early_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,'EDIT','PENDING','PENDING')",(request_id,user))
    return RedirectResponse('/apply/late-early/my',status_code=303)

@router.post('/apply/late-early/{request_id}/withdraw')
async def withdraw(request: Request, request_id: int):
    user = uid(request)
    form = await request.form()
    check_csrf(request,form)
    with db() as conn:
        row=conn.execute("UPDATE late_early_requests SET status='WITHDRAWN',withdrawn_at=now(),updated_at=now() WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' RETURNING request_id",(request_id,user)).fetchone()
        if not row: raise HTTPException(409,'取り下げできる届出がありません')
        conn.execute("INSERT INTO late_early_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,'WITHDRAW','PENDING','WITHDRAWN')",(request_id,user))
    return RedirectResponse('/apply/late-early/my',status_code=303)

@router.get('/apply/late-early/approvals')
def approvals(request: Request):
    user = uid(request)
    with db() as conn:
        if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s',(user,)).fetchone():
            raise HTTPException(403,'承認者のみ閲覧できます')
        rows = conn.execute('''SELECT r.*,u.display_name AS applicant_name,a.display_name AS approver_name FROM late_early_requests r LEFT JOIN workflow_users u ON u.user_id=r.applicant_user_id LEFT JOIN workflow_approvers a ON a.user_id=r.approver_user_id WHERE r.status='PENDING' ORDER BY r.applied_at DESC LIMIT 100''').fetchall()
    return page('遅刻・早退届 承認待ち一覧','<a class="btn secondary" href="/apply">申請TOPへ</a>'+cards(request,rows,approver=True))

@router.post('/apply/late-early/{request_id}/decision')
async def decision(request: Request, request_id: int):
    user = uid(request)
    form = await request.form()
    check_csrf(request,form)
    decision_value = val(form,'decision',20)
    if decision_value not in ('APPROVED','REJECTED'):
        raise HTTPException(422,'承認・却下の指定が不正です')
    comment = str(form.get('comment','')).strip()
    if len(comment)>1000: raise HTTPException(422,'コメントが長すぎます')
    with db() as conn:
        row=conn.execute("UPDATE late_early_requests SET status=%s,decision_comment=%s,decided_at=now(),updated_at=now() WHERE request_id=%s AND approver_user_id=%s AND status='PENDING' RETURNING request_id",(decision_value,comment,request_id,user)).fetchone()
        if not row: raise HTTPException(409,'担当承認者の申請中データのみ処理できます')
        conn.execute('INSERT INTO late_early_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,%s,%s,%s)',(request_id,user,decision_value,'PENDING',decision_value))
    return RedirectResponse('/apply/late-early/approvals',status_code=303)
