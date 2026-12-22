"""遅刻・早退届の申請・編集・取り下げ・承認処理。
既存の LINE WORKS OAuth セッションと Neon PostgreSQL を使用。
"""
import os
import secrets
from datetime import date, datetime, time
from calendar import monthrange
from html import escape
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from app.approval_html import render_decision_form
from app.core.database import connect
from app.routers.self_approval_policy import is_admin, validate_self_approver, validate_self_decision

router = APIRouter()
TYPES = {'late': '遅刻', 'early': '早退'}

def h(v):
    return escape(str(v if v is not None else ''), quote=True)

def user(request):
    uid = request.session.get('user_id')
    if not isinstance(uid, str) or not uid:
        raise HTTPException(401, 'ログインが必要です')
    return uid

def db():
    url = os.getenv('DATABASE_URL')
    if not url:
        raise HTTPException(503, 'DATABASE_URLが設定されていません')
    return connect(url, row_factory=dict_row, connect_timeout=10)

def csrf(request):
    if not request.session.get('late_early_csrf'):
        request.session['late_early_csrf'] = secrets.token_urlsafe(32)
    return request.session['late_early_csrf']

def verify(request, form):
    expected = request.session.get('late_early_csrf')
    if not isinstance(expected, str) or not secrets.compare_digest(expected, str(form.get('csrf', ''))):
        raise HTTPException(403, 'CSRF検証に失敗しました')

def field(form, name, limit=1000):
    value = str(form.get(name, '')).strip()
    if not value or len(value) > limit:
        raise HTTPException(422, f'{name}を確認してください')
    return value

def parsed(form):
    typ = field(form, 'request_type', 10)
    if typ not in TYPES:
        raise HTTPException(422, '申請区分が不正です')
    try:
        deadline = date.fromisoformat(field(form, 'approval_deadline', 10))
        target = date.fromisoformat(field(form, 'target_date', 10))
        scheduled = time.fromisoformat(field(form, 'scheduled_time', 5))
        actual = time.fromisoformat(field(form, 'actual_time', 5))
    except ValueError:
        raise HTTPException(422, '日付・時刻を確認してください')
    if (typ == 'late' and actual <= scheduled) or (typ == 'early' and actual >= scheduled):
        raise HTTPException(422, '遅刻・早退の時刻の前後関係が正しくありません')
    return (field(form, 'approver_user_id', 200), deadline, target, typ, scheduled, actual, field(form, 'reason', 1000))

def page(title, body):
    return HTMLResponse(f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{h(title)}</title><link rel="stylesheet" href="/static/style.css"><style>
.late-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}}.late-form .field{{margin:15px 0}}.late-form label{{display:block;font-weight:700;margin-bottom:7px}}.late-form input,.late-form select,.late-form textarea{{box-sizing:border-box;display:block;width:100%;padding:11px;border:1px solid #aab9c9;border-radius:9px;font:inherit;background:#fff}}.late-form .choices{{display:flex;gap:12px;flex-wrap:wrap}}.late-form .choice{{display:flex;align-items:center;gap:7px;padding:10px 14px;background:#f5f8fd;border:1px solid #dbe5f1;border-radius:10px;cursor:pointer}}.late-form .choice input{{width:auto;margin:0}}.late-form .actions{{display:flex;gap:8px;flex-wrap:wrap}}.late-note{{color:#586b80}}@media(max-width:600px){{.late-grid{{grid-template-columns:1fr}}}}
</style></head><body><main class="page"><header class="header"><div class="eyebrow">APPLICATION FORM</div><h1>{h(title)}</h1><p class="sub">必要事項を入力して承認者に申請します。</p></header><section class="card">{body}</section></main><script src="/static/late_early_validation.js?v=1" defer></script></body></html>''',headers={'Cache-Control':'no-store','Pragma':'no-cache'})

def add_months(day, months=3):
    y = day.year + (day.month - 1 + months)//12
    m = (day.month - 1 + months)%12 + 1
    return date(y,m,min(day.day,monthrange(y,m)[1]))

def form_page(request, record=None):
    user(request)
    record = record or {}
    with db() as conn:
        approvers = conn.execute('SELECT user_id,display_name FROM workflow_approvers ORDER BY display_name').fetchall()
    if not approvers:
        raise HTTPException(503, '承認者が登録されていません')
    def get(key, default=''):
        v = record.get(key, default)
        return h(v.strftime('%H:%M') if isinstance(v, time) else v)
    opts = ''.join(f'<option value="{h(a["user_id"])}" {"selected" if a["user_id"]==record.get("approver_user_id") else ""}>{h(a["display_name"])}</option>' for a in approvers)
    selected = record.get('request_type','late')
    choices = ''.join(f'<label class="choice"><input type="radio" name="request_type" value="{k}" {"checked" if k==selected else ""} required>{v}</label>' for k,v in TYPES.items())
    editing = bool(record.get('request_id'))
    action = f'/apply/late-early/{record["request_id"]}/edit' if editing else '/apply/late-early/submit'
    today = date.today()
    body = f'''<form class="late-form" method="post" action="{action}"><input type="hidden" name="csrf" value="{h(csrf(request))}">
<div class="field"><label for="late-approver">承認者</label><select id="late-approver" name="approver_user_id" required><option value="">選択してください</option>{opts}</select></div>
<div class="field"><label for="late-deadline">承認期限</label><input id="late-deadline" type="date" name="approval_deadline" value="{get('approval_deadline',add_months(today))}" required></div>
<div class="field"><label>届出区分</label><div class="choices">{choices}</div></div>
<div class="field"><label for="late-date">対象日</label><input id="late-date" type="date" name="target_date" value="{get('target_date',today)}" required></div>
<div class="late-grid"><div class="field"><label for="late-scheduled">所定時刻（遅刻：始業、早退：終業）</label><input id="late-scheduled" type="time" name="scheduled_time" value="{get('scheduled_time','09:00')}" required></div><div class="field"><label for="late-actual">実際の時刻（遅刻：出勤、早退：退勤）</label><input id="late-actual" type="time" name="actual_time" value="{get('actual_time','09:30')}" required></div></div>
<div class="field"><label for="late-reason">理由</label><textarea id="late-reason" name="reason" rows="4" maxlength="1000" required>{get('reason')}</textarea></div>
<p class="late-note">時刻は24時間表記です。遅刻は実際の時刻が所定時刻より後、早退は前になるよう入力してください。</p>
<div class="actions"><button class="btn primary" type="submit">{'更新する' if editing else '申請する'}</button><a class="btn secondary" href="/apply/my?kind=late_early">自分の申請一覧</a><a class="btn secondary" href="/apply">申請メニューに戻る</a></div></form>'''
    return page('遅刻・早退届' + ('（編集）' if editing else ''), body)

@router.get('/apply/late-early/new')
def new(request: Request):
    return form_page(request)

@router.post('/apply/late-early/submit')
async def submit(request: Request):
    uid = user(request)
    form = await request.form()
    verify(request,form)
    data = parsed(form)
    with db() as conn:
        if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s',(data[0],)).fetchone():
            raise HTTPException(422, '承認者が不正です')
        validate_self_approver(conn, uid, data[0])
        rid = conn.execute('''INSERT INTO late_early_requests(applicant_user_id,approver_user_id,approval_deadline,target_date,request_type,scheduled_time,actual_time,reason) VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING request_id''',(uid,*data)).fetchone()['request_id']
        conn.execute("INSERT INTO late_early_request_history(request_id,actor_user_id,action,new_status) VALUES(%s,%s,'CREATE','PENDING')",(rid,uid))
    return RedirectResponse(f'/apply/late-early/complete?request_id={rid}',status_code=303)

@router.get('/apply/late-early/complete')
def complete(request: Request, request_id:int):
    uid = user(request)
    with db() as conn:
        row = conn.execute('SELECT request_type FROM late_early_requests WHERE request_id=%s AND applicant_user_id=%s',(request_id,uid)).fetchone()
    if not row:
        raise HTTPException(404, '申請が見つかりません')
    return page('申請完了',f'<p>{h(TYPES[row["request_type"]])}届を受け付けました。</p><p>申請番号：{request_id}</p><div class="actions"><a class="btn primary" href="/apply/my?kind=late_early">自分の申請一覧</a><a class="btn secondary" href="/apply">申請メニューへ</a></div>')

@router.get('/apply/late-early/{request_id}/edit')
def edit(request:Request,request_id:int):
    uid=user(request)
    with db() as conn:
        row=conn.execute("SELECT * FROM late_early_requests WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING'",(request_id,uid)).fetchone()
    if not row:
        raise HTTPException(404, '編集できる申請がありません')
    return form_page(request,row)

@router.post('/apply/late-early/{request_id}/edit')
async def edit_save(request:Request,request_id:int):
    uid=user(request)
    form=await request.form()
    verify(request,form)
    data=parsed(form)
    with db() as conn:
        if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s',(data[0],)).fetchone():
            raise HTTPException(422, '承認者が不正です')
        validate_self_approver(conn, uid, data[0])
        row=conn.execute("""UPDATE late_early_requests SET approver_user_id=%s,approval_deadline=%s,target_date=%s,request_type=%s,scheduled_time=%s,actual_time=%s,reason=%s,updated_at=now() WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' RETURNING request_id""",(*data,request_id,uid)).fetchone()
        if not row:
            raise HTTPException(409,'申請中のみ編集できます')
        conn.execute("INSERT INTO late_early_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,'EDIT','PENDING','PENDING')",(request_id,uid))
    return RedirectResponse('/apply/my?kind=late_early',status_code=303)

@router.post('/apply/late-early/{request_id}/withdraw')
async def withdraw(request:Request,request_id:int):
    uid=user(request)
    form=await request.form()
    verify(request,form)
    with db() as conn:
        row=conn.execute("UPDATE late_early_requests SET status='WITHDRAWN',withdrawn_at=now(),updated_at=now() WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' RETURNING request_id",(request_id,uid)).fetchone()
        if not row:
            raise HTTPException(409, '申請中のみ取り下げできます')
        conn.execute("INSERT INTO late_early_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,'WITHDRAW','PENDING','WITHDRAWN')",(request_id,uid))
    return RedirectResponse('/apply/my?kind=late_early',status_code=303)

@router.get('/apply/late-early/approvals')
def approvals(request:Request):
    uid=user(request)
    with db() as conn:
        if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s AND is_active=TRUE',(uid,)).fetchone():
            raise HTTPException(403,'承認者のみ閲覧できます')
        rows=conn.execute("""SELECT r.*,u.display_name applicant_name,a.display_name approver_name FROM late_early_requests r LEFT JOIN workflow_users u ON u.user_id=r.applicant_user_id LEFT JOIN workflow_approvers a ON a.user_id=r.approver_user_id WHERE r.status='PENDING' ORDER BY r.applied_at DESC LIMIT 100""").fetchall()
        admin=is_admin(conn,uid)
    cards=[]
    for r in rows:
        act=''
        if str(r['approver_user_id'])==uid and (str(r['applicant_user_id'])!=uid or admin):
            act=render_decision_form(
                action=f'/apply/late-early/{r["request_id"]}/decision',
                csrf_field='csrf',
                csrf_value=csrf(request),
                comment_label='承認・却下コメント',
                comment_maxlength=1000,
                form_class='late-form',
                actions_class='actions',
                approve_button_class='btn primary',
                reject_button_class='btn secondary',
            )
        cards.append(f'''<article class="card"><h2>{h(TYPES[r['request_type']])}届　#{r['request_id']}</h2><p>申請者：{h(r['applicant_name'] or r['applicant_user_id'])}　承認者：{h(r['approver_name'] or r['approver_user_id'])}</p><p>対象日：{h(r['target_date'])}　所定：{str(r['scheduled_time'])[:5]}　実際：{str(r['actual_time'])[:5]}</p><p>理由：{h(r['reason'])}</p>{act}</article>''')
    return page('遅刻・早退届 承認待ち一覧',''.join(cards) or '<p>該当する申請はありません。</p>')

@router.post('/apply/late-early/{request_id}/decision')
async def decision(request:Request,request_id:int):
    uid=user(request)
    form=await request.form()
    verify(request,form)
    status=field(form,'decision',20)
    if status not in ('APPROVED','REJECTED'):
        raise HTTPException(422,'処理区分が不正です')
    comment=str(form.get('comment','')).strip()
    if len(comment)>1000:
        raise HTTPException(422,'コメントが長すぎます')
    with db() as conn:
        if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s AND is_active=TRUE',(uid,)).fetchone():
            raise HTTPException(403,'有効な承認者のみ操作できます')
        eligible=conn.execute("SELECT 1 FROM late_early_requests WHERE request_id=%s AND approver_user_id=%s AND status='PENDING'",(request_id,uid)).fetchone()
        if not eligible:
            raise HTTPException(409,'担当承認者の申請中データのみ処理できます')
        validate_self_decision(conn,'late_early',request_id,uid)
        row=conn.execute("UPDATE late_early_requests SET status=%s,decision_comment=%s,decided_at=now(),updated_at=now() WHERE request_id=%s AND approver_user_id=%s AND status='PENDING' RETURNING request_id",(status,comment,request_id,uid)).fetchone()
        if not row:
            raise HTTPException(409,'担当承認者の申請中データのみ処理できます')
        conn.execute('INSERT INTO late_early_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,%s,%s,%s)',(request_id,uid,status,'PENDING',status))
    return RedirectResponse('/apply/late-early/approvals',status_code=303)
