"""統合承認一覧: 休暇・住所・氏名・通勤・給与賞与振込口座。"""
import os
import secrets
import logging
from html import escape
from datetime import datetime, date
from calendar import monthrange
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, HTTPException, Query, Form
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()
log = logging.getLogger(__name__)
STATUS = {'PENDING':'承認待ち','APPROVED':'承認済み','REJECTED':'却下','WITHDRAWN':'取り下げ'}
KIND = {'all':'すべて','leave':'休暇申請','address':'住所変更申請','name':'氏名変更申請','commute':'通勤定期代変更届','bank':'給与・賞与振込口座届','late_early':'遅刻・早退届','holidaywork':'休日出勤申請'}
LEAVE = {'all':'すべて','paid':'有給休暇','summer':'夏季休暇','special':'特別休暇','absence':'欠勤'}
PERIOD = {'3m':'直近3か月','1y':'1年以内','all':'全期間'}
TABLES = {'leave':('leave_requests','leave_request_history'), 'address':('address_requests','address_request_history'), 'name':('name_change_requests','name_change_request_history'), 'commute':('commute_requests','commute_request_history'), 'bank':('bank_requests','bank_request_history'), 'late_early':('late_early_requests','late_early_request_history'),'holidaywork':('holidaywork_requests','holidaywork_request_history')}
REASONS={'new':'新規登録','change':'口座変更','other':'その他'}
TARGETS={'salary':'給与','bonus':'賞与','both':'給与・賞与の両方'}

def h(value): return escape(str(value if value is not None else ''), quote=True)
def uid(request):
    value=request.session.get('user_id')
    return value if isinstance(value,str) and value else None

def db():
    url=os.getenv('DATABASE_URL')
    if not url: raise HTTPException(503,'DATABASE_URLが未設定です')
    return psycopg.connect(url,row_factory=dict_row,connect_timeout=10)

def months_ago(d,n):
    y=d.year+(d.month-1-n)//12
    m=(d.month-1-n)%12+1
    return date(y,m,min(d.day,monthrange(y,m)[1]))

def select(name,label,options,value,extra=''):
    opts=''.join(f'<option value="{h(k)}" {"selected" if k==value else ""}>{h(v)}</option>' for k,v in options.items())
    return f'<label {extra}>{h(label)}<select name="{h(name)}">{opts}</select></label>'

def segment_html(segments):
    if not isinstance(segments,list): return ''
    cards=[]
    for seg in segments:
        if not isinstance(seg,dict): continue
        title=seg.get('kind') or seg.get('type') or '交通区間'
        line=seg.get('line') or seg.get('route') or ''
        origin=seg.get('from') or seg.get('from_station') or ''
        dest=seg.get('to') or seg.get('to_station') or ''
        amount=seg.get('amount') or seg.get('price') or ''
        if not any((line,origin,dest,amount)): continue
        cards.append(f'<div class="route"><strong>{h(title)}</strong><div>{h(line)}</div><div>{h(origin)} → {h(dest)}</div><div>{h(amount)} 円</div></div>')
    return ''.join(cards)


# 暗号化された口座データから、表示を許可する銀行名と支店番号だけを取り出す。
def bank_display_fields(rows, current_user, approver_view=False):
    from cryptography.fernet import Fernet, InvalidToken
    import json
    ids=[int(r['request_id']) for r in rows if r['kind']=='bank']
    if not ids: return {}
    secret=os.getenv('BANK_FERNET_KEY')
    if not secret: raise HTTPException(503,'BANK_FERNET_KEYが未設定です')
    try: cipher=Fernet(secret.encode('ascii'))
    except (ValueError,TypeError): raise HTTPException(503,'暗号化キーが不正です')
    query='SELECT request_id,account_payload_encrypted FROM bank_requests WHERE request_id=ANY(%s)'
    args=[ids]
    if not approver_view:
        query+=' AND applicant_user_id=%s'
        args.append(current_user)
    with db() as conn:
        records=conn.execute(query,args).fetchall()
    output={}
    for record in records:
        try:
            payload=json.loads(cipher.decrypt(record['account_payload_encrypted'].encode('ascii')).decode('utf-8'))
            output[record['request_id']]=(str(payload.get('bank_name','')),str(payload.get('branch_code','')))
        except (InvalidToken,ValueError,TypeError,KeyError,UnicodeDecodeError,AttributeError) as exc:
            log.warning('銀行情報の復号に失敗 request_id=%s',record['request_id'])
            raise HTTPException(503,'銀行情報を表示できません。暗号化キーを確認してください') from exc
    return output

@router.get('/apply/approvals',response_class=HTMLResponse)
def approval_list(request:Request,status:str=Query('PENDING'),period:str=Query('3m'),kind:str=Query('all'),leave_type:str=Query('all'),approver:str=Query('all'),page:int=Query(1,ge=1,le=100000)):
    user=uid(request)
    if not user:return RedirectResponse('/auth/login',status_code=303)
    if status not in ('all',*STATUS) or period not in PERIOD or kind not in KIND or leave_type not in LEAVE:
        raise HTTPException(422,'検索条件が不正です')
    if kind!='leave':leave_type='all'
    with db() as conn:
        approvers=conn.execute('SELECT user_id,display_name FROM workflow_approvers ORDER BY display_name').fetchall()
    allowed={a['user_id'] for a in approvers}
    if user not in allowed:raise HTTPException(403,'承認者のみ閲覧できます')
    if approver!='all' and approver not in allowed:raise HTTPException(422,'承認者が不正です')
    token=request.session.get('approval_csrf')
    if not isinstance(token,str):
        token=secrets.token_urlsafe(32)
        request.session['approval_csrf']=token
    since=None if period=='all' else months_ago(datetime.now(ZoneInfo('Asia/Tokyo')).date(),3 if period=='3m' else 12)
    sqls=[]; params=[]
    for typ,(table,_) in TABLES.items():
        if kind not in ('all',typ):continue
        where=[]; args=[]
        if approver!='all':where.append('r.approver_user_id=%s');args.append(approver)
        if status!='all':where.append('r.status=%s');args.append(status)
        if since:where.append('r.applied_at >= %s');args.append(since)
        if typ=='leave' and leave_type!='all':where.append('r.leave_type=%s');args.append(leave_type)
        details={
          'leave':'r.leave_type::text AS subtype,r.leave_date AS target_date,r.leave_days AS leave_days,r.reason::text AS details,NULL::jsonb AS segments,NULL::numeric AS total_amount',
          'address':'r.address_type::text AS subtype,r.change_date AS target_date,NULL::numeric AS leave_days,r.new_address::text AS details,NULL::jsonb AS segments,NULL::numeric AS total_amount',
          'name':"NULL::text AS subtype,r.change_date AS target_date,NULL::numeric AS leave_days,CONCAT(r.old_name,' → ',r.new_name,' / ',COALESCE(r.reason,'')) AS details,NULL::jsonb AS segments,NULL::numeric AS total_amount",
          'commute':'NULL::text AS subtype,r.change_date AS target_date,NULL::numeric AS leave_days,r.residence::text AS details,r.segments AS segments,r.total_amount AS total_amount',
          'bank':"r.transfer_target::text AS subtype,r.effective_date AS target_date,NULL::numeric AS leave_days,CONCAT(COALESCE(r.change_reason,''),'|',COALESCE(r.account_last4,'')) AS details,NULL::jsonb AS segments,NULL::numeric AS total_amount",
            'late_early':"r.request_type::text AS subtype,r.target_date AS target_date,NULL::numeric AS leave_days,CONCAT('所定：',to_char(r.scheduled_time,'HH24:MI'),' / 実際：',to_char(r.actual_time,'HH24:MI'),' / ',COALESCE(r.reason,'')) AS details,NULL::jsonb AS segments,NULL::numeric AS total_amount",
          'holidaywork':"NULL::text AS subtype,r.holiday_work_date AS target_date,NULL::numeric AS leave_days,CONCAT('勤務：',to_char(r.start_time,'HH24:MI'),'～',to_char(r.end_time,'HH24:MI'),' / 休憩：',r.break_minutes,'分 / 振替休日：',COALESCE(r.substitute_holiday::text,'なし'),' / 業務：',COALESCE(r.holiday_work_detail,''),' / 理由：',COALESCE(r.holiday_work_reason,'')) AS details,NULL::jsonb AS segments,NULL::numeric AS total_amount"
        }[typ]
        sqls.append(f'''SELECT '{typ}'::text AS kind,r.request_id,r.applied_at,r.status,r.approval_deadline,r.decision_comment,r.approver_user_id,wa.display_name AS approver_name,wu.display_name AS applicant_name,{details}
          FROM {table} r LEFT JOIN workflow_users wu ON wu.user_id=r.applicant_user_id LEFT JOIN workflow_approvers wa ON wa.user_id=r.approver_user_id
          WHERE {' AND '.join(where) if where else 'TRUE'}''')
        params.extend(args)
    union=' UNION ALL '.join(sqls)
    try:
        with db() as conn:
            total=conn.execute('SELECT count(*) AS n FROM ('+union+') q',params).fetchone()['n']
            rows=conn.execute('SELECT * FROM ('+union+') q ORDER BY applied_at DESC,kind,request_id DESC LIMIT %s OFFSET %s',[*params,20,(page-1)*20]).fetchall()
    except psycopg.Error as exc:
        log.exception('承認一覧取得エラー')
        raise HTTPException(503,'承認一覧を取得できませんでした') from exc
    filters=(select('status','ステータス',{'all':'すべて',**STATUS},status)+select('period','期間',PERIOD,period)+select('kind','申請種類',KIND,kind)+select('approver','承認者',{'all':'全承認者',**{a['user_id']:a['display_name'] for a in approvers}},approver)+select('leave_type','休暇種類',LEAVE,leave_type,'id="leave-type-field"'))
    bank_info=bank_display_fields(rows,user,True)
    cards=[]
    for r in rows:
        typ=r['kind']; target=h(r['target_date'])
        if typ=='leave': detail=f'<dt>休暇種類</dt><dd>{h(LEAVE.get(r["subtype"],r["subtype"]))}</dd><dt>休暇日</dt><dd>{target}</dd><dt>日数</dt><dd>{h(r["leave_days"])}</dd><dt>理由</dt><dd>{h(r["details"])}</dd>'
        elif typ=='address': detail=f'<dt>住所変更日</dt><dd>{target}</dd><dt>住所形態</dt><dd>{h(r["subtype"])}</dd><dt>新住所</dt><dd>{h(r["details"])}</dd>'
        elif typ=='name': detail=f'<dt>氏名変更日</dt><dd>{target}</dd><dt>変更内容</dt><dd>{h(r["details"])}</dd>'
        elif typ=='late_early': detail=f'<dt>対象日</dt><dd>{target}</dd><dt>届出区分</dt><dd>{h({"late":"遅刻","early":"早退"}.get(r["subtype"],r["subtype"]))}</dd><dt>申請内容</dt><dd>{h(r["details"])}</dd>'
        elif typ=='holidaywork': detail=f'<dt>休日出勤日</dt><dd>{target}</dd><dt>申請内容</dt><dd>{h(r["details"])}</dd>'
        elif typ=='commute': detail=f'<dt>変更日</dt><dd>{target}</dd><dt>居住地</dt><dd>{h(r["details"])}</dd><dt>交通経路</dt><dd>{segment_html(r["segments"]) or "登録区間なし"}</dd><dt>合計</dt><dd>{h(r["total_amount"])} 円</dd>'
        else:
            bank_name,branch_code=bank_info.get(r['request_id'],('',''))
            reason,last4=(str(r['details'] or '')+'|').split('|',1)[:2]
            detail=f'<dt>銀行名</dt><dd>{h(bank_name)}</dd><dt>支店番号</dt><dd>{h(branch_code)}</dd><dt>変更適用日</dt><dd>{target}</dd><dt>変更理由</dt><dd>{h(REASONS.get(reason,reason))}</dd><dt>振込対象</dt><dd>{h(TARGETS.get(r["subtype"],r["subtype"]))}</dd><dt>口座番号</dt><dd>***{h(last4)}</dd>'
        if r['status']=='PENDING' and r['approver_user_id']==user:
            action=f'''<form method="post" action="/apply/approvals/{typ}/{r['request_id']}/decision" onsubmit="return confirm('確定しますか？');"><input type="hidden" name="csrf_token" value="{h(token)}"><label>コメント（任意）<textarea name="comment" maxlength="2000"></textarea></label><div class="actions"><button class="btn primary" name="decision" value="APPROVED">承認</button><button class="btn secondary" name="decision" value="REJECTED">却下</button></div></form>'''
        elif r['status'] in ('APPROVED','REJECTED') and r['approver_user_id']==user:
            label='承認を取り消す' if r['status']=='APPROVED' else '却下を取り消す'
            action=(f'<p>処理結果：{h(STATUS[r["status"]])} {h(r["decision_comment"])}</p>'
                    f'<form method="post" action="/apply/approvals/{typ}/{r["request_id"]}/undo" '
                    f'onsubmit="return confirm(&#39;処理を取り消して承認待ちに戻しますか？&#39;);">'
                    f'<input type="hidden" name="csrf_token" value="{h(token)}">'
                    f'<input type="hidden" name="expected_status" value="{h(r["status"])}">'
                    f'<button class="btn secondary" type="submit">{label}</button></form>')
        elif r['status']=='PENDING':action='<p>担当承認者のみ操作できます。</p>'
        else:action=f'<p>処理結果：{h(STATUS.get(r["status"],r["status"]))} {h(r["decision_comment"])}</p>'
        applied=r['applied_at']
        if applied and applied.tzinfo:applied=applied.astimezone(ZoneInfo('Asia/Tokyo'))
        applied_text=applied.strftime('%Y/%m/%d %H:%M') if applied else ''
        cards.append(f'''<article class="approval-card status-{h(r["status"].lower())}"><div class="head"><strong>{h(KIND[typ])}　申請番号：{h(r['request_id'])}</strong><span class="status-badge">{h(STATUS.get(r['status'],r['status']))}</span></div><dl><dt>申請者</dt><dd>{h(r['applicant_name'] or '氏名未登録')}</dd><dt>申請日時</dt><dd>{h(applied_text)}</dd><dt>承認者</dt><dd>{h(r['approver_name'] or '氏名未登録')}</dd>{detail}<dt>承認期限</dt><dd>{h(r['approval_deadline'])}</dd></dl>{action}</article>''')
    pages=max(1,(total+19)//20)
    def link(p):return '/apply/approvals?'+urlencode(dict(status=status,period=period,kind=kind,leave_type=leave_type,approver=approver,page=p))
    nav=f'<p>検索結果：{total}件 / {page}ページ目（全{pages}ページ）</p>'
    if page>1:nav+=f'<a class="btn secondary" href="{h(link(page-1))}">前へ</a> '
    if page<pages:nav+=f'<a class="btn secondary" href="{h(link(page+1))}">次へ</a>'
    html=f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>承認一覧</title><link rel="stylesheet" href="/static/style.css"><style>.filters{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}}.filters label{{display:block;font-weight:700}}select,textarea{{display:block;width:100%;box-sizing:border-box;padding:10px;margin-top:6px;border:1px solid #aab9c9;border-radius:8px}}.approval-list{{display:grid;gap:14px;margin-top:18px}}.approval-card{{background:white;border:1px solid #dbe5f1;border-radius:14px;padding:18px;overflow-wrap:anywhere}}.approval-card.status-withdrawn,.approval-card.status-rejected{{background:#e5e7eb;border-color:#cbd5e1}}.status-badge{{display:inline-block;padding:5px 12px;border-radius:999px;font-weight:700;background:#2563eb;color:#fff}}.status-approved .status-badge{{background:#15803d;color:#fff}}.status-rejected .status-badge{{background:#dc2626;color:#fff}}.status-withdrawn .status-badge{{background:#fff;color:#111827;border:1px solid #cbd5e1}}.head{{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}}dl{{display:grid;grid-template-columns:110px minmax(0,1fr);gap:9px}}dt{{color:#64748b}}dd{{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}}.route{{border:1px solid #dbe5f1;background:#f5f9ff;border-radius:10px;padding:10px;margin:6px 0}}@media(max-width:480px){{dl{{grid-template-columns:1fr}}}}</style></head><body><main class="page"><header class="header"><h1>承認一覧</h1><p>登録済み承認者は全件閲覧できます。操作は担当承認者のみ可能です。</p></header><section class="card"><form method="get" action="/apply/approvals"><div class="filters">{filters}</div><div class="actions"><button class="btn primary">検索</button><a class="btn secondary" href="/apply/approvals">条件をリセット</a></div></form></section><div class="approval-list">{''.join(cards) or '<p>該当する申請はありません。</p>'}</div><nav>{nav}</nav><div class="actions"><a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></main><script>(function(){{const kind=document.querySelector('[name="kind"]'),leave=document.querySelector('[name="leave_type"]'),box=document.getElementById('leave-type-field');function update(){{const show=kind.value==='leave';box.hidden=!show;box.style.display=show?'':'none';leave.disabled=!show;if(!show)leave.value='all';}}kind.addEventListener('change',update);update();}})();</script></body></html>'''
    return HTMLResponse(html,headers={'Cache-Control':'no-store'})

@router.post('/apply/approvals/{kind}/{request_id}/decision')
def decide(request:Request,kind:str,request_id:int,csrf_token:str=Form(...),decision:str=Form(...),comment:str=Form('')):
    user=uid(request)
    if not user:raise HTTPException(401,'ログインが必要です')
    expected=request.session.get('approval_csrf')
    if not isinstance(expected,str) or not secrets.compare_digest(expected,csrf_token):raise HTTPException(403,'確認トークンが無効です')
    if kind not in TABLES:raise HTTPException(422,'申請種類が不正です')
    if decision not in ('APPROVED','REJECTED'):raise HTTPException(422,'承認または却下を選択してください')
    if len(comment)>2000:raise HTTPException(422,'コメントは2000文字以内です')
    table,history=TABLES[kind]
    try:
        with db() as conn:
            if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s',(user,)).fetchone():raise HTTPException(403,'承認者ではありません')
            row=conn.execute(f'''UPDATE {table} SET status=%s,decided_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP,decision_comment=%s WHERE request_id=%s AND approver_user_id=%s AND status='PENDING' RETURNING request_id''',(decision,comment.strip(),request_id,user)).fetchone()
            if row is None:raise HTTPException(409,'担当者ではないか、すでに処理済みです')
            conn.execute(f'''INSERT INTO {history}(request_id,actor_user_id,action,old_status,new_status) VALUES(%s,%s,%s,'PENDING',%s)''',(request_id,user,decision,decision))
    except psycopg.Error as exc:
        log.exception('承認DB更新失敗')
        raise HTTPException(503,'承認・却下のDB更新に失敗しました') from exc
    return RedirectResponse('/apply/approvals',status_code=303)


# 承認・却下の取り消し。担当承認者のみ、履歴を残して承認待ちへ戻す。
@router.post('/apply/approvals/{kind}/{request_id}/undo')
def undo_decision(request: Request, kind: str, request_id: int,
                  csrf_token: str = Form(...), expected_status: str = Form(...)):
    user = uid(request)
    if not user:
        raise HTTPException(401, 'ログインが必要です')
    token = request.session.get('approval_csrf')
    if not isinstance(token, str) or not secrets.compare_digest(token, csrf_token):
        raise HTTPException(403, '確認トークンが無効です')
    if kind not in TABLES or expected_status not in ('APPROVED', 'REJECTED'):
        raise HTTPException(422, '取り消し対象が不正です')
    table, history = TABLES[kind]
    try:
        with db() as conn:
            if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s', (user,)).fetchone():
                raise HTTPException(403, '承認者ではありません')
            row = conn.execute(f'''UPDATE {table}
                SET status='PENDING', decided_at=NULL, decision_comment=NULL,
                    updated_at=CURRENT_TIMESTAMP
                WHERE request_id=%s AND approver_user_id=%s AND status=%s
                RETURNING request_id''', (request_id, user, expected_status)).fetchone()
            if row is None:
                raise HTTPException(409, '担当者ではないか、状態がすでに変更されています')
            conn.execute(f'''INSERT INTO {history}
                (request_id, actor_user_id, action, old_status, new_status)
                VALUES (%s,%s,%s,%s,'PENDING')''',
                (request_id, user, 'UNDO_APPROVAL' if expected_status=='APPROVED' else 'UNDO_REJECTION', expected_status))
    except psycopg.Error as exc:
        log.exception('承認・却下取り消しDB更新失敗')
        raise HTTPException(503, '承認・却下の取り消しに失敗しました') from exc
    return RedirectResponse('/apply/approvals?status=all', status_code=303)
