qz"""通勤定期代変更届: 登録・編集・取り下げ・個別承認。管理者のみ本人指定・承認可。"""
import os, json, secrets
from decimal import Decimal, InvalidOperation
from html import escape
import psycopg
from fastapi import APIRouter, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from app.routers.self_approval_policy import validate_self_approver, validate_self_decision

router=APIRouter()
KINDS=['新区間（電車１）','新区間（電車２）','新区間（電車３）','新区間（バス１）','交通用具利用の場合']
PREFIX=['train1','train2','train3','bus1','vehicle']
def db():return psycopg.connect(os.environ['DATABASE_URL'])
def uid(req):
    u=req.session.get('user_id')
    if not u:raise HTTPException(401,'LINE WORKSでログインしてください')
    return str(u)
def h(v):return escape(str(v if v is not None else ''),quote=True)
def csrf(req):
    if not req.session.get('commute_csrf'):req.session['commute_csrf']=secrets.token_urlsafe(32)
    return req.session['commute_csrf']
def check(req,t):
    if not secrets.compare_digest(csrf(req),t):raise HTTPException(403,'CSRF検証に失敗しました')
def is_approver(c,u):
    return c.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s AND is_active=TRUE',(u,)).fetchone() is not None
def layout(title,body):
    return f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{h(title)}</title><link rel="stylesheet" href="/static/style.css"><style>body{{background:#f4f7fb;font-family:system-ui,sans-serif}}main{{max-width:800px;margin:auto;padding:16px}}.card{{background:white;padding:24px;border-radius:14px}}label{{display:block;margin:12px 0}}input,select,textarea{{width:100%;box-sizing:border-box;padding:10px}}details{{border:1px solid #ccd7e6;padding:12px;margin:10px 0;border-radius:9px}}summary{{cursor:pointer;font-weight:bold}}.btn,button{{display:inline-block;background:#1766ae;color:white;padding:11px 16px;border:0;border-radius:7px;text-decoration:none;margin:5px}}</style></head><body><main><section class="card"><h1>{h(title)}</h1>{body}</section></main></body></html>'''
def parse(f):
    seg=[];total=Decimal('0')
    for i,(name,p) in enumerate(zip(KINDS,PREFIX)):
        raw=str(f.get(f'amount_{i}',f.get(p+'_price',''))).strip()
        try:amount=Decimal(raw or '0')
        except InvalidOperation:raise HTTPException(422,name+'の金額が不正です')
        if not amount.is_finite() or amount<0 or amount>9999999999 or amount.as_tuple().exponent < -2:raise HTTPException(422,name+'の金額が不正です')
        total+=amount
        seg.append({'kind':name,'from':str(f.get(f'from_{i}',f.get(p+'_start','')))[:200],
                    'to':str(f.get(f'to_{i}',f.get(p+'_end','')))[:200],
                    'line':str(f.get(f'line_{i}',f.get(p+'_line',f.get('vehicle_type','') if i==4 else '')))[:200],
                    'amount':str(amount)})
    if total>9999999999:raise HTTPException(422,'合計金額が上限を超えています')
    return seg,total
def reason(f):
    if f.get('reason'):return str(f['reason'])[:100]
    codes={'move':'転居','transfer':'転勤・異動','office_move':'事務所移転','price_change':'料金改定','route_change':'経路変更','other':'その他'}
    return (codes.get(str(f.get('change_reason','')),'その他')+('：'+str(f['reason_other']) if f.get('reason_other') else ''))[:100]
def form(req,row):
    with db() as c:approvers=c.execute('SELECT user_id,display_name FROM workflow_approvers WHERE is_active=TRUE ORDER BY display_name').fetchall()
    opts=''.join(f'<option value="{h(a)}" {"selected" if str(a)==str(row["approver_user_id"]) else ""}>{h(n)}</option>' for a,n in approvers)
    kinds=''.join(f'<option value="{h(x)}" {"selected" if x==row["reason"] else ""}>{h(x)}</option>' for x in ['転居','勤務地変更','経路変更','運賃改定','新規','その他'])
    segments=row['segments']
    if isinstance(segments,str):segments=json.loads(segments)
    blocks=''
    for i,label in enumerate(KINDS):
        s=segments[i] if i<len(segments) else {}
        blocks+=f'''<details><summary>{label}</summary><label>路線・交通機関<input name="line_{i}" value="{h(s.get('line',''))}"></label><label>出発地<input name="from_{i}" value="{h(s.get('from',''))}"></label><label>到着地<input name="to_{i}" value="{h(s.get('to',''))}"></label><label>金額<input type="number" min="0" step="1" class="amount" name="amount_{i}" value="{h(s.get('amount','0'))}"></label></details>'''
    target=f'/apply/commute/{row["request_id"]}/edit'
    body=f'''<form method="post" action="{target}"><input type="hidden" name="csrf" value="{h(csrf(req))}"><label>承認者<select name="approver_user_id" required>{opts}</select></label><label>承認期限<input type="date" name="approval_deadline" value="{h(row['approval_deadline'])}"></label><label>変更日<input type="date" name="change_date" required value="{h(row['change_date'])}"></label><label>居住地<input name="residence" required value="{h(row['residence'])}"></label><label>変更理由<select name="reason">{kinds}</select></label>{blocks}<p><button type="button" onclick="calc()">合計計算</button><strong id="sum"></strong></p><button>更新する</button><a class="btn" href="/apply/my?kind=commute">申請一覧へ</a></form><script>function calc(){{let n=0;document.querySelectorAll('.amount').forEach(e=>n+=Number(e.value||0));document.getElementById('sum').textContent=n.toLocaleString('ja-JP')+'円'}}calc()</script>'''
    return HTMLResponse(layout('通勤定期代変更届（編集）',body),headers={'Cache-Control':'no-store'})
def owned(c,rid,u,lock=False):
    r=c.execute('SELECT request_id,approver_user_id,approval_deadline,change_date,residence,reason,segments,status FROM commute_requests WHERE request_id=%s AND applicant_user_id=%s'+(' FOR UPDATE' if lock else ''),(rid,u)).fetchone()
    if not r:raise HTTPException(404,'申請が見つかりません')
    return dict(zip(['request_id','approver_user_id','approval_deadline','change_date','residence','reason','segments','status'],r))
@router.post('/apply/commute/submit')
async def submit(req:Request):
    u=uid(req);f=await req.form();check(req,str(f.get('csrf','')))
    approver=str(f.get('approver_user_id') or f.get('approver_id') or '')
    seg,total=parse(f);aid=str(f.get('address_request_id','')).strip()
    with db() as c:
        validate_self_approver(c,u,approver)
        if not is_approver(c,approver):raise HTTPException(422,'承認者が不正です')
        if aid:
            try:address_id=int(aid)
            except ValueError:raise HTTPException(422,'住所変更申請番号が不正です')
            r=c.execute('SELECT 1 FROM address_requests WHERE request_id=%s AND applicant_user_id=%s AND commute_change=TRUE',(address_id,u)).fetchone()
            if not r:raise HTTPException(403,'住所変更申請を確認できません')
        else:address_id=None
        rid=c.execute('''INSERT INTO commute_requests(applicant_user_id,approver_user_id,address_request_id,approval_deadline,change_date,residence,reason,segments,total_amount) VALUES(%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s) RETURNING request_id''',(u,approver,address_id,str(f.get('approval_deadline')) or None,str(f.get('change_date')),str(f.get('residence',''))[:500],reason(f),json.dumps(seg,ensure_ascii=False),total)).fetchone()[0]
        c.execute('INSERT INTO commute_request_history(request_id,actor_user_id,action,new_status) VALUES(%s,%s,%s,%s)',(rid,u,'CREATE','PENDING'))
    return RedirectResponse(f'/apply/commute/complete?request_id={rid}',status_code=303)
@router.get('/apply/commute/complete',response_class=HTMLResponse)
def completed(req:Request,request_id:int):
    u=uid(req)
    with db() as c:
        if not c.execute('SELECT 1 FROM commute_requests WHERE request_id=%s AND applicant_user_id=%s',(request_id,u)).fetchone():raise HTTPException(404)
    return HTMLResponse(layout('申請完了',f'<p>通勤定期代変更届を受け付けました。</p><p>申請番号：{request_id}</p><a class="btn" href="/apply/my?kind=commute">自分の申請一覧へ</a><a class="btn" href="/apply">申請メニューへ戻る</a>'),headers={'Cache-Control':'no-store'})
@router.get('/apply/commute/{rid}/complete')
def old_complete(req:Request,rid:int):return RedirectResponse(f'/apply/commute/complete?request_id={rid}',status_code=303)
@router.get('/apply/commute/{rid}/edit')
def edit(req:Request,rid:int):
    with db() as c:r=owned(c,rid,uid(req))
    if r['status']!='PENDING':raise HTTPException(409,'申請中のみ編集できます')
    return form(req,r)
@router.post('/apply/commute/{rid}/edit')
async def save(req:Request,rid:int):
    u=uid(req);f=await req.form();check(req,str(f.get('csrf','')))
    seg,total=parse(f);approver=str(f.get('approver_user_id') or f.get('approver_id') or '')
    with db() as c:
        r=owned(c,rid,u,True)
        if r['status']!='PENDING':raise HTTPException(409,'申請中のみ編集できます')
        validate_self_approver(c,u,approver)
        if not is_approver(c,approver):raise HTTPException(422,'承認者が不正です')
        c.execute('UPDATE commute_requests SET approver_user_id=%s,approval_deadline=%s,change_date=%s,residence=%s,reason=%s,segments=%s::jsonb,total_amount=%s,updated_at=NOW() WHERE request_id=%s',(approver,str(f.get('approval_deadline')) or None,str(f.get('change_date')),str(f.get('residence',''))[:500],reason(f),json.dumps(seg,ensure_ascii=False),total,rid))
        c.execute('INSERT INTO commute_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,%s,%s,%s)',(rid,u,'EDIT','PENDING','PENDING'))
    return RedirectResponse('/apply/my?kind=commute',status_code=303)
@router.post('/apply/commute/{rid}/withdraw')
def withdraw(req:Request,rid:int,csrf:str=Form(...)):
    u=uid(req);check(req,csrf)
    with db() as c:
        r=owned(c,rid,u,True)
        if r['status']!='PENDING':raise HTTPException(409,'申請中のみ取り下げできます')
        c.execute("UPDATE commute_requests SET status='WITHDRAWN',withdrawn_at=NOW(),updated_at=NOW() WHERE request_id=%s",(rid,))
        c.execute('INSERT INTO commute_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,%s,%s,%s)',(rid,u,'WITHDRAW','PENDING','WITHDRAWN'))
    return RedirectResponse('/apply/my?kind=commute',status_code=303)
@router.get('/apply/commute/approvals',response_class=HTMLResponse)
def approvals(req:Request):
    u=uid(req)
    with db() as c:
        if not is_approver(c,u):raise HTTPException(403,'承認者のみ閲覧できます')
        rows=c.execute('SELECT request_id,applicant_user_id,approver_user_id,status,residence,reason,total_amount FROM commute_requests ORDER BY applied_at DESC LIMIT 200').fetchall()
        admin=c.execute('SELECT 1 FROM workflow_admins WHERE user_id=%s',(u,)).fetchone() is not None
    cards=[]
    for rid,app,appr,status,residence,why,amount in rows:
        action=''
        if status=='PENDING' and str(appr)==u and (str(app)!=u or admin):
            action=f'''<form method="post" action="/apply/commute/{rid}/decision"><input type="hidden" name="csrf" value="{h(csrf(req))}"><label>コメント<textarea name="comment"></textarea></label><button name="decision" value="APPROVED">承認</button><button name="decision" value="REJECTED">却下</button></form>'''
        cards.append(f'<div class="card"><h3>申請番号 {rid} / {h(status)}</h3><p>申請者：{h(app)} / 承認者：{h(appr)}</p><p>{h(residence)} / {h(why)} / {h(amount)}円</p>{action}</div>')
    return HTMLResponse(layout('通勤定期代変更届・承認一覧',''.join(cards) or '申請はありません'))
@router.post('/apply/commute/{rid}/decision')
def decision(req:Request,rid:int,csrf:str=Form(...),decision:str=Form(...),comment:str=Form('')):
    u=uid(req);check(req,csrf)
    if decision not in ('APPROVED','REJECTED'):raise HTTPException(422,'不正な処理です')
    with db() as c:
        if not is_approver(c,u):raise HTTPException(403)
        row=c.execute('SELECT approver_user_id,status FROM commute_requests WHERE request_id=%s FOR UPDATE',(rid,)).fetchone()
        if not row:raise HTTPException(404)
        if str(row[0])!=u:raise HTTPException(403,'担当承認者のみ処理できます')
        if row[1]!='PENDING':raise HTTPException(409,'処理済みの申請です')
        validate_self_decision(c,'commute',rid,u)
        c.execute('UPDATE commute_requests SET status=%s,decision_comment=%s,decided_at=NOW(),updated_at=NOW() WHERE request_id=%s',(decision,comment[:2000],rid))
        c.execute('INSERT INTO commute_request_history(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,%s,%s,%s)',(rid,u,decision,'PENDING',decision))
    return RedirectResponse('/apply/commute/approvals',status_code=303)
@router.get('/apply/commute/mine')
def mine(req:Request):
    uid(req)
    return RedirectResponse('/apply/my?kind=commute',status_code=303)
