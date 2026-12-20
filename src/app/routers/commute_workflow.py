"""Standalone commute request workflow for existing FastAPI app.
Install psycopg[binary], python-multipart. Include router in main.py.
Assumes request.session['user_id'] from LINE WORKS OAuth.
"""
import os
import json
import secrets
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from html import escape
from urllib.parse import quote

import psycopg
from fastapi import APIRouter, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()
KINDS = ['新区間（電車１）', '新区間（電車２）', '新区間（電車３）', '新区間（バス１）', '交通用具利用の場合']


def db():
    return psycopg.connect(os.environ['DATABASE_URL'])


def user(request):
    uid = request.session.get('user_id')
    if not uid:
        raise HTTPException(401, 'LINE WORKSでログインしてください')
    return str(uid)


def token(request):
    if 'commute_csrf' not in request.session:
        request.session['commute_csrf'] = secrets.token_urlsafe(32)
    return request.session['commute_csrf']


def verify(request, csrf):
    if not secrets.compare_digest(token(request), csrf):
        raise HTTPException(403, 'CSRF検証に失敗しました')


def esc(value):
    return escape(str(value if value is not None else ''), quote=True)


def options(approvers, selected=''):
    return ''.join(f'<option value="{esc(uid)}" {"selected" if str(uid)==str(selected) else ""}>{esc(name)}</option>' for uid,name in approvers)


def load_approvers(conn):
    with conn.cursor() as c:
        c.execute('SELECT user_id, display_name FROM workflow_approvers ORDER BY display_name')
        return c.fetchall()


def is_approver(conn, uid):
    with conn.cursor() as c:
        c.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s', (uid,))
        return c.fetchone() is not None


def segment_fields(segments):
    blocks=[]
    for i, label in enumerate(KINDS):
        seg = segments[i] if i < len(segments) else {}
        fields = ''.join(f'<label>{title}<input name="{key}_{i}" value="{esc(seg.get(key,""))}"></label>' for key,title in [('from','乗車地・出発地'),('to','降車地・到着地'),('line','路線・交通機関')])
        blocks.append(f'<details><summary>{label}</summary><div class="grid">{fields}<label>金額（円）<input class="amount" type="number" min="0" step="0.01" name="amount_{i}" value="{esc(seg.get("amount", ""))}"></label></div></details>')
    return ''.join(blocks)


def layout(title, body):
    return f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)}</title><style>
body{{font-family:system-ui,sans-serif;background:#f3f6fa;color:#233044;margin:0;padding:18px}}main{{max-width:820px;margin:auto}}.card{{background:white;padding:22px;border-radius:14px;box-shadow:0 2px 10px #ccd4dd;margin:14px 0}}h1{{font-size:1.4rem}}label{{display:block;margin:12px 0;font-weight:600}}input,select,textarea{{box-sizing:border-box;width:100%;padding:11px;border:1px solid #aeb8c4;border-radius:7px;font-size:1rem}}.grid{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}details{{border:1px solid #ccd5e0;border-radius:9px;margin:10px 0;padding:12px}}summary{{cursor:pointer;font-weight:700}}button,.btn{{background:#1667b7;color:white;border:0;border-radius:7px;padding:11px 16px;cursor:pointer;display:inline-block;text-decoration:none;margin:5px}}.danger{{background:#a92c3b}}.muted{{color:#657181}}@media(max-width:600px){{.grid{{grid-template-columns:1fr}}}}</style></head><body><main><div class="card"><h1>{esc(title)}</h1>{body}</div></main></body></html>'''


def parse_segments(form):
    """Accept both the original apply.py form and the workflow edit form."""
    segments=[]
    total=Decimal('0')
    for i,label in enumerate(KINDS):
        prefix=['train1','train2','train3','bus1','vehicle'][i]
        raw=str(form.get(f'amount_{i}', form.get(f'{prefix}_price',''))).strip()
        try:
            amount=Decimal(raw or '0')
        except InvalidOperation:
            raise HTTPException(422, f'{label}の金額が不正です')
        if not amount.is_finite() or amount<0 or amount>Decimal('9999999999') or amount.as_tuple().exponent < -2:
            raise HTTPException(422, f'{label}の金額が不正です')
        total+=amount
        line=str(form.get(f'line_{i}',form.get(f'{prefix}_line',form.get('vehicle_type','') if i==4 else '')))[:200]
        segments.append({'kind':label,
          'from':str(form.get(f'from_{i}',form.get(f'{prefix}_start','')))[:200],
          'to':str(form.get(f'to_{i}',form.get(f'{prefix}_end','')))[:200],
          'line':line, 'amount':str(amount)})
    if total>Decimal('9999999999.99'):
        raise HTTPException(422,'合計金額が上限を超えています')
    return segments,total


def get_reason(form):
    if form.get('reason'):
        return str(form['reason'])[:100]
    codes={'move':'転居','transfer':'転勤・異動','office_move':'事務所移転',
           'price_change':'料金改定','route_change':'経路変更','other':'その他'}
    key=str(form.get('change_reason',''))
    reason=codes.get(key,'その他')
    detail=str(form.get('reason_other','')).strip()
    return (reason + ('：'+detail if detail else ''))[:100]


def form_page(request, row=None, prefill=None):
    uid=user(request)
    row=row or {}
    prefill=prefill or {}
    with db() as conn:
        approvers=load_approvers(conn)
    edit=bool(row)
    target=f'/apply/commute/{row["request_id"]}/edit' if edit else '/apply/commute/submit'
    residence=row.get('residence') or prefill.get('residence','')
    change_date=row.get('change_date') or prefill.get('change_date') or date.today()
    reason=row.get('reason') or prefill.get('reason','')
    deadline=row.get('approval_deadline') or (date.today()+timedelta(days=90))
    reason_options=''.join(f'<option value="{esc(x)}" {"selected" if str(reason)==x else ""}>{esc(x)}</option>' for x in ['転居','勤務地変更','経路変更','運賃改定','新規','その他'])
    segments=row.get('segments') or []
    if isinstance(segments,str): segments=json.loads(segments)
    body=f'''<form method="post" action="{target}"><input type="hidden" name="csrf" value="{esc(token(request))}"><input type="hidden" name="address_request_id" value="{esc(row.get('address_request_id') or prefill.get('address_request_id',''))}">
<label>承認者<select name="approver_user_id" required><option value="">選択してください</option>{options(approvers,row.get('approver_user_id',''))}</select></label>
<div class="grid"><label>承認期限<input type="date" name="approval_deadline" value="{esc(deadline)}"></label><label>変更日<input type="date" name="change_date" required value="{esc(change_date)}"></label></div>
<label>居住地<input name="residence" required maxlength="500" value="{esc(residence)}"></label><label>変更理由<select name="reason">{reason_options}</select></label>
<h2>新区間</h2><p class="muted">各区間は初期状態で閉じています。必要な区間を開いて入力してください。</p>{segment_fields(segments)}
<p><button type="button" onclick="calc()">合計計算</button> <strong id="total">{esc(row.get('total_amount','0'))} 円</strong></p>
<button type="submit">{'更新する' if edit else '申請する'}</button><a class="btn" href="/apply/my">自分の申請一覧へ</a></form>
<script>function calc(){{let n=0;document.querySelectorAll('.amount').forEach(x=>{{n+=Number(x.value||0)}});document.getElementById('total').textContent=n.toLocaleString('ja-JP')+' 円';}}calc();</script>'''
    return HTMLResponse(layout('通勤定期代変更届' + ('（編集）' if edit else ''),body))


def get_prefill(uid, address_id):
    if not address_id: return {}
    try: rid=int(address_id)
    except ValueError: raise HTTPException(400,'住所変更申請番号が不正です')
    with db() as conn, conn.cursor() as c:
        c.execute('SELECT new_address, change_date FROM address_requests WHERE request_id=%s AND applicant_user_id=%s AND commute_change=TRUE',(rid,uid))
        row=c.fetchone()
    if not row: raise HTTPException(404,'対象の住所変更申請が見つかりません')
    return {'residence':row[0],'change_date':row[1],'reason':'転居','address_request_id':rid}


@router.get('/apply/commute', response_class=HTMLResponse)
def commute_new(request:Request, address_request_id:str=''):
    return form_page(request,prefill=get_prefill(user(request),address_request_id))


@router.post('/apply/commute/submit')
async def commute_submit(request:Request):
    uid=user(request)
    f=await request.form()
    verify(request,str(f.get('csrf','')))
    segments,total=parse_segments(f)
    approver=str(f.get('approver_user_id') or f.get('approver_id') or '')
    address_id=str(f.get('address_request_id','')).strip()
    if address_id: get_prefill(uid,address_id)
    with db() as conn:
        if not is_approver(conn,approver): raise HTTPException(422,'承認者が不正です')
        with conn.cursor() as c:
            c.execute('''INSERT INTO commute_requests(applicant_user_id,approver_user_id,address_request_id,approval_deadline,change_date,residence,reason,segments,total_amount)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s) RETURNING request_id''',
            (uid,approver,int(address_id) if address_id else None,str(f.get('approval_deadline')) or None,str(f.get('change_date')),str(f.get('residence',''))[:500],get_reason(f),json.dumps(segments,ensure_ascii=False),total))
            rid=c.fetchone()[0]
            c.execute('INSERT INTO commute_request_history(request_id,actor_user_id,action,new_status) VALUES(%s,%s,%s,%s)',(rid,uid,'CREATE','PENDING'))
    return RedirectResponse(f'/apply/commute/{rid}/complete',status_code=303)


@router.get('/apply/commute/{rid}/complete',response_class=HTMLResponse)
def complete(request:Request,rid:int):
    uid=user(request)
    with db() as conn,conn.cursor() as c:
        c.execute('SELECT 1 FROM commute_requests WHERE request_id=%s AND applicant_user_id=%s',(rid,uid))
        if not c.fetchone(): raise HTTPException(404)
    return HTMLResponse(layout('申請完了',f'<p>通勤定期代変更届（申請番号 {rid}）を受け付けました。</p><a class="btn" href="/apply/commute/mine">通勤申請一覧へ</a>'))


def get_owned(conn,rid,uid,lock=False):
    with conn.cursor() as c:
        c.execute('SELECT request_id,approver_user_id,address_request_id,approval_deadline,change_date,residence,reason,segments,total_amount,status FROM commute_requests WHERE request_id=%s AND applicant_user_id=%s'+(' FOR UPDATE' if lock else ''),(rid,uid))
        r=c.fetchone()
    if not r: raise HTTPException(404,'申請が見つかりません')
    keys=['request_id','approver_user_id','address_request_id','approval_deadline','change_date','residence','reason','segments','total_amount','status']
    return dict(zip(keys,r))


@router.get('/apply/commute/{rid}/edit',response_class=HTMLResponse)
def edit_form(request:Request,rid:int):
    uid=user(request)
    with db() as conn: row=get_owned(conn,rid,uid)
    if row['status']!='PENDING': raise HTTPException(409,'申請中のみ編集できます')
    return form_page(request,row=row)


@router.post('/apply/commute/{rid}/edit')
async def edit_save(request:Request,rid:int):
    uid=user(request)
    f=await request.form()
    verify(request,str(f.get('csrf','')))
    segments,total=parse_segments(f)
    approver=str(f.get('approver_user_id') or f.get('approver_id') or '')
    with db() as conn:
        row=get_owned(conn,rid,uid,lock=True)
        if row['status']!='PENDING': raise HTTPException(409,'申請中のみ編集できます')
        if not is_approver(conn,approver): raise HTTPException(422,'承認者が不正です')
        with conn.cursor() as c:
            c.execute('''UPDATE commute_requests SET approver_user_id=%s,approval_deadline=%s,change_date=%s,residence=%s,reason=%s,segments=%s::jsonb,total_amount=%s,updated_at=NOW() WHERE request_id=%s''',
            (approver,str(f.get('approval_deadline')) or None,str(f.get('change_date')),str(f.get('residence',''))[:500],get_reason(f),json.dumps(segments,ensure_ascii=False),total,rid))
            c.execute('INSERT INTO commute_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,%s,%s,%s)',(rid,uid,'EDIT','PENDING','PENDING'))
    return RedirectResponse('/apply/commute/mine',status_code=303)


@router.post('/apply/commute/{rid}/withdraw')
async def withdraw(request:Request,rid:int,csrf:str=Form(...)):
    uid=user(request);verify(request,csrf)
    with db() as conn:
        row=get_owned(conn,rid,uid,lock=True)
        if row['status']!='PENDING': raise HTTPException(409,'申請中のみ取り下げできます')
        with conn.cursor() as c:
            c.execute("UPDATE commute_requests SET status='WITHDRAWN',withdrawn_at=NOW(),updated_at=NOW() WHERE request_id=%s",(rid,))
            c.execute('INSERT INTO commute_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,%s,%s,%s)',(rid,uid,'WITHDRAW','PENDING','WITHDRAWN'))
    return RedirectResponse('/apply/commute/mine',status_code=303)


def listing(request,approval=False):
    uid=user(request)
    with db() as conn:
        if approval and not is_approver(conn,uid): raise HTTPException(403,'承認者のみ閲覧できます')
        with conn.cursor() as c:
            c.execute('''SELECT r.request_id,r.applicant_user_id,r.approver_user_id,r.change_date,r.residence,r.reason,r.total_amount,r.status,u.display_name,a.display_name
              FROM commute_requests r LEFT JOIN workflow_users u ON u.user_id=r.applicant_user_id
              LEFT JOIN workflow_approvers a ON a.user_id=r.approver_user_id ORDER BY r.applied_at DESC LIMIT 200''' if approval else '''SELECT r.request_id,r.applicant_user_id,r.approver_user_id,r.change_date,r.residence,r.reason,r.total_amount,r.status,u.display_name,a.display_name
              FROM commute_requests r LEFT JOIN workflow_users u ON u.user_id=r.applicant_user_id
              LEFT JOIN workflow_approvers a ON a.user_id=r.approver_user_id WHERE r.applicant_user_id=%s ORDER BY r.applied_at DESC LIMIT 200''',() if approval else (uid,))
            rows=c.fetchall()
    cards=[]
    for rid,applicant,approver,day,residence,reason,amount,status,appname,apprname in rows:
        actions=''
        if status=='PENDING' and not approval:
            actions=f'''<a class="btn" href="/apply/commute/{rid}/edit">編集</a><form method="post" action="/apply/commute/{rid}/withdraw" onsubmit="return confirm('取り下げますか？')" style="display:inline"><input type="hidden" name="csrf" value="{esc(token(request))}"><button class="danger">取り下げ</button></form>'''
        if status=='PENDING' and approval and approver==uid:
            actions=f'''<form method="post" action="/apply/commute/{rid}/decision"><input type="hidden" name="csrf" value="{esc(token(request))}"><label>コメント<textarea name="comment"></textarea></label><button name="decision" value="APPROVED">承認</button><button class="danger" name="decision" value="REJECTED">却下</button></form>'''
        cards.append(f'<div class="card"><b>#{rid}　{esc(status)}</b><p>申請者：{esc(appname or applicant)} / 承認者：{esc(apprname or approver)}</p><p>変更日：{esc(day)} / 居住地：{esc(residence)}</p><p>理由：{esc(reason)} / 合計：{esc(amount)}円</p>{actions}</div>')
    return HTMLResponse(layout('通勤定期代変更届・'+('承認一覧' if approval else '自分の申請一覧'),''.join(cards) or '<p>対象の申請はありません。</p>'))


@router.get('/apply/commute/mine',response_class=HTMLResponse)
def mine(request:Request):return listing(request)


@router.get('/apply/commute/approvals',response_class=HTMLResponse)
def approvals(request:Request):return listing(request,True)


@router.post('/apply/commute/{rid}/decision')
async def decision(request:Request,rid:int,csrf:str=Form(...),decision:str=Form(...),comment:str=Form('')):
    uid=user(request);verify(request,csrf)
    if decision not in ('APPROVED','REJECTED'): raise HTTPException(422,'不正な処理です')
    with db() as conn:
        if not is_approver(conn,uid): raise HTTPException(403)
        with conn.cursor() as c:
            c.execute('SELECT approver_user_id,status FROM commute_requests WHERE request_id=%s FOR UPDATE',(rid,))
            row=c.fetchone()
            if not row: raise HTTPException(404)
            if row[0]!=uid: raise HTTPException(403,'担当承認者のみ処理できます')
            if row[1]!='PENDING': raise HTTPException(409,'処理済みの申請です')
            c.execute('UPDATE commute_requests SET status=%s,decision_comment=%s,decided_at=NOW(),updated_at=NOW() WHERE request_id=%s',(decision,comment[:2000],rid))
            c.execute('INSERT INTO commute_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,%s,%s,%s)',(rid,uid,decision,'PENDING',decision))
    return RedirectResponse('/apply/commute/approvals',status_code=303)
