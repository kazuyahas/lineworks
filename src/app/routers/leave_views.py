import os
import secrets
from datetime import datetime, date
from calendar import monthrange
from html import escape
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, Query, HTTPException, Form
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()
STATUS = {'PENDING':'申請中','APPROVED':'承認済み','REJECTED':'却下','WITHDRAWN':'取り下げ'}
KIND = {'all':'すべて','leave':'休暇申請','address':'住所変更申請'}
LEAVE = {'all':'すべて','paid':'有給休暇','summer':'夏季休暇','special':'特別休暇','absence':'欠勤'}
PERIOD = {'3m':'直近3か月','1y':'1年以内','all':'全期間'}
PAGE_SIZE = 20

def h(v):
    return escape(str(v if v is not None else ''), quote=True)

def option(name, label, values, selected):
    return '<label>'+h(label)+'<select name="'+h(name)+'">'+''.join(
        '<option value="'+h(k)+'" '+('selected' if k==selected else '')+'>'+h(v)+'</option>'
        for k,v in values.items())+'</select></label>'

def months_ago(day, n):
    y=day.year+(day.month-1-n)//12
    m=(day.month-1-n)%12+1
    return date(y,m,min(day.day,monthrange(y,m)[1]))

def load_rows(user, role, status, period, kind, leave_type, page):
    url=os.getenv('DATABASE_URL')
    if not url:
        raise HTTPException(503,'DATABASE_URLが未設定です')
    since=None
    today=datetime.now(ZoneInfo('Asia/Tokyo')).date()
    if period != 'all':
        since=months_ago(today, 3 if period=='3m' else 12)
    field='applicant_user_id' if role=='applicant' else 'approver_user_id'
    clauses=[]
    params=[]
    for table, typ in [('leave_requests','leave'),('address_requests','address')]:
        if kind not in ('all',typ) or (typ=='address' and leave_type!='all'):
            continue
        where=[f'r.{field}=%s']
        args=[user]
        if status!='all':
            where.append('r.status=%s');args.append(status)
        if since:
            where.append('r.applied_at >= %s');args.append(since)
        if typ=='leave' and leave_type!='all':
            where.append('r.leave_type=%s');args.append(leave_type)
        details=('r.leave_date AS target_date, r.leave_type AS subtype, r.leave_days, r.reason AS details'
                 if typ=='leave' else
                 "r.change_date AS target_date, r.address_type AS subtype, NULL::numeric AS leave_days, r.new_address AS details")
        clauses.append(f'''SELECT '{typ}'::text AS kind, r.request_id, r.applied_at,
            r.approval_deadline, r.status, r.decision_comment, r.applicant_user_id,
            wu.display_name AS applicant_name, wa.display_name AS approver_name,
            {details}
            FROM {table} r
            LEFT JOIN workflow_users wu ON wu.user_id=r.applicant_user_id
            LEFT JOIN workflow_approvers wa ON wa.user_id=r.approver_user_id
            WHERE {' AND '.join(where)}''')
        params.extend(args)
    if not clauses:
        return [],0
    union=' UNION ALL '.join(clauses)
    with psycopg.connect(url,row_factory=dict_row,connect_timeout=10) as conn:
        total=conn.execute('SELECT COUNT(*) AS n FROM ('+union+') q',params).fetchone()['n']
        rows=conn.execute('SELECT * FROM ('+union+') q ORDER BY applied_at DESC, kind, request_id DESC LIMIT %s OFFSET %s',
                          [*params,PAGE_SIZE,(page-1)*PAGE_SIZE]).fetchall()
    return rows,total

def render(title, filters, cards, nav):
    return HTMLResponse(f'''<!doctype html><html lang="ja"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>{h(title)}</title>
    <link rel="stylesheet" href="/static/style.css"><style>
    .filters{{display:flex;flex-wrap:wrap;gap:12px;align-items:end}}.filters label{{display:grid;gap:4px}}
    .filters select{{min-width:120px;padding:9px}}.request-card{{margin:14px 0;padding:15px;border:1px solid #cbd5e1;border-radius:12px}}
    .request-card dl{{display:grid;grid-template-columns:100px 1fr;gap:8px;overflow-wrap:anywhere}}
    .request-card dt{{font-weight:bold}}.request-card dd{{margin:0;white-space:pre-wrap}}
    .request-card .actions{{display:flex;flex-wrap:wrap;gap:10px;margin-top:14px}}
    </style></head><body><main class="page"><header class="header"><h1>{h(title)}</h1></header>
    <section class="card">{filters}</section><section class="card">{cards or '<p>該当する申請はありません。</p>'}
    <nav>{nav}</nav></section><div class="actions"><a class="btn secondary" href="/apply">申請メニューへ戻る</a></div>
    </main></body></html>''',headers={'Cache-Control':'no-store'})

def make_filters(path,status,period,kind,leave_type):
    values={'all':'すべて',**STATUS}
    return f'''<form method="get" action="{path}" class="filters">
    {option('status','ステータス',values,status)}
    {option('period','期間',PERIOD,period)}
    {option('kind','申請種類',KIND,kind)}
    {option('leave_type','休暇種類',LEAVE,leave_type)}
    <button class="btn primary" type="submit">検索</button></form>'''

def pagination(path,total,page,status,period,kind,leave_type):
    pages=max(1,(total+PAGE_SIZE-1)//PAGE_SIZE)
    def link(p,text):
        query=urlencode({'page':p,'status':status,'period':period,'kind':kind,'leave_type':leave_type})
        return f'<a class="btn secondary" href="{path}?{h(query)}">{text}</a>'
    return f'<p>{total}件 / {page}ページ目（全{pages}ページ）</p>'+(
        link(page-1,'前へ') if page>1 else '')+(' '+link(page+1,'次へ') if page<pages else '')

def validate(status,period,kind,leave_type):
    if status not in ('all',*STATUS) or period not in PERIOD or kind not in KIND or leave_type not in LEAVE:
        raise HTTPException(422,'検索条件が不正です')

def detail(r):
    if r['kind']=='leave':
        return f'''<dt>休暇種類</dt><dd>{h(LEAVE.get(r['subtype'],r['subtype']))}</dd>
        <dt>休暇日</dt><dd>{h(r['target_date'])}</dd><dt>日数</dt><dd>{h(r['leave_days'])}日</dd>
        <dt>理由</dt><dd>{h(r['details'])}</dd>'''
    labels={'own':'持ち家','rent':'賃貸','parent':'親元','company_house':'社宅','company_contract':'会社契約'}
    return f'''<dt>住所変更日</dt><dd>{h(r['target_date'])}</dd>
    <dt>住所形態</dt><dd>{h(labels.get(r['subtype'],r['subtype']))}</dd>
    <dt>新住所</dt><dd>{h(r['details'])}</dd>'''

@router.get('/apply/my',response_class=HTMLResponse)
def my_requests(request:Request,status:str=Query('PENDING'),period:str=Query('3m'),
                kind:str=Query('all'),leave_type:str=Query('all'),page:int=Query(1,ge=1,le=100000)):
    user=request.session.get('user_id')
    if not isinstance(user,str) or not user:
        return RedirectResponse('/auth/login',status_code=303)
    validate(status,period,kind,leave_type)
    token=request.session.get('withdraw_csrf')
    if not isinstance(token,str):
        token=secrets.token_urlsafe(32)
        request.session['withdraw_csrf']=token
    rows,total=load_rows(user,'applicant',status,period,kind,leave_type,page)
    cards=[]
    for r in rows:
        actions=''
        if r['status']=='PENDING' and r['kind']=='leave':
            actions=f'''<div class="actions"><a class="btn primary" href="/apply/leave/{r['request_id']}/edit">編集する</a>
            <form method="post" action="/apply/leave/{r['request_id']}/withdraw" onsubmit="return confirm('取り下げますか？');">
            <input type="hidden" name="csrf_token" value="{h(token)}"><button class="btn secondary" type="submit">取り下げる</button></form></div>'''
        elif r['status']=='PENDING' and r['kind']=='address':
            actions='<p class="note">住所変更申請の編集・取り下げは未実装です。</p>'
        cards.append(f'''<article class="request-card"><h3>{h(KIND[r['kind']])} No.{h(r['request_id'])}　{h(STATUS[r['status']])}</h3>
        <dl><dt>申請日時</dt><dd>{h(r['applied_at'].astimezone(ZoneInfo('Asia/Tokyo')).strftime('%Y/%m/%d %H:%M'))}</dd>
        <dt>承認者</dt><dd>{h(r['approver_name'] or '氏名未登録')}</dd>
        <dt>承認期限</dt><dd>{h(r['approval_deadline'])}</dd>{detail(r)}
        <dt>承認コメント</dt><dd>{h(r['decision_comment'])}</dd></dl>{actions}</article>''')
    return render('自分の申請一覧',make_filters('/apply/my',status,period,kind,leave_type),''.join(cards),
                  pagination('/apply/my',total,page,status,period,kind,leave_type))
