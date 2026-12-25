"""統合承認一覧。管理者のみ本人承認を許可し、承認・却下の戻しにも対応。"""
import os
import secrets
import json
from cryptography.fernet import InvalidToken
from . import bank_submit as bank_common
from datetime import date, datetime
from calendar import monthrange
from html import escape
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, HTTPException, Query, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from app.approval_html import render_decision_form
from app.core.database import connect
from app.routers.self_approval_policy import validate_self_decision, is_admin, TABLES as REQUEST_TABLES

router=APIRouter()
STATUS={'PENDING':'承認待ち','APPROVED':'承認済み','REJECTED':'却下','WITHDRAWN':'取り下げ'}
KIND={'all':'すべて','leave':'休暇申請','address':'住所変更申請','name':'氏名変更申請','commute':'通勤定期代変更届','bank':'給与・賞与振込口座届','late_early':'遅刻・早退届','holidaywork':'休日出勤申請','overtime':'残業届'}
LEAVE={'all':'すべて','paid':'有給休暇','summer':'夏季休暇','special':'特別休暇','absence':'欠勤'}
PERIOD={'3m':'直近3か月','1y':'1年以内','all':'全期間'}
HISTORY={'leave':'leave_request_history','address':'address_request_history','name':'name_change_request_history','commute':'commute_request_history','bank':'bank_request_history','late_early':'late_early_request_history','holidaywork':'holidaywork_request_history','overtime':'overtime_request_history'}
DETAILS={
 'leave':("r.leave_date","r.leave_type::text","CONCAT('日数：',r.leave_days,' / 理由：',COALESCE(r.reason,''))"),
 'address':("r.change_date","r.address_type::text","r.new_address::text"),
 'name':("r.change_date","NULL::text","CONCAT(r.old_name,' → ',r.new_name,' / ',COALESCE(r.reason,''))"),
 'commute':("r.change_date","NULL::text","CONCAT('居住地：',COALESCE(r.residence,''),' / 合計：',COALESCE(r.total_amount,0),'円')"),
 'bank':("r.effective_date","r.transfer_target::text","CONCAT('変更理由：',COALESCE(r.change_reason,''),' / 口座番号：***',COALESCE(r.account_last4,''))"),
 'late_early':("r.target_date","r.request_type::text","CONCAT('所定：',to_char(r.scheduled_time,'HH24:MI'),' / 実際：',to_char(r.actual_time,'HH24:MI'),' / ',COALESCE(r.reason,''))"),
 'holidaywork':("r.holiday_work_date","NULL::text","CONCAT('勤務：',to_char(r.start_time,'HH24:MI'),'～',to_char(r.end_time,'HH24:MI'),' / 休憩：',r.break_minutes,'分 / 振替休日：',COALESCE(r.substitute_holiday::text,'なし'),' / 業務：',COALESCE(r.holiday_work_detail,''),' / 理由：',COALESCE(r.holiday_work_reason,''))"),
 'overtime':("r.overtime_date","NULL::text","CONCAT('開始：',to_char(r.start_time,'HH24:MI'),' / 終了：',COALESCE(to_char(r.end_time,'HH24:MI'),'未入力'),' / 業務内容：',r.work_description,' / 残業理由：',r.overtime_reason)"),
}
def h(v):return escape(str(v if v is not None else ''),quote=True)
BANK_TARGETS={'salary':'給与','bonus':'賞与','both':'給与・賞与の両方'}
LATE_EARLY_TYPES={'late':'遅刻','early':'早退'}
BANK_REASONS={'new':'新規登録','change':'口座変更','other':'その他'}
def bank_names(rows):
    ids=[int(r['request_id']) for r in rows if r['kind']=='bank']
    if not ids:return {}
    with db() as conn:
        records=conn.execute('SELECT request_id,account_payload_encrypted FROM bank_requests WHERE request_id=ANY(%s)',(ids,)).fetchall()
    cipher=bank_common.key()
    result={}
    for rec in records:
        try:
            data=json.loads(cipher.decrypt(rec['account_payload_encrypted'].encode('ascii')).decode('utf-8'))
            result[rec['request_id']]=(str(data.get('bank_name','')),str(data.get('branch_name','')))
        except (InvalidToken,ValueError,TypeError,UnicodeError,KeyError,AttributeError) as exc:
            raise HTTPException(503,'銀行情報を表示できません。暗号化キーを確認してください') from exc
    return result

def db():
    if not os.getenv('DATABASE_URL'):raise HTTPException(503,'DATABASE_URLが未設定です')
    return connect(os.environ['DATABASE_URL'],row_factory=dict_row,connect_timeout=10)
def uid(request):
    v=request.session.get('user_id')
    return v if isinstance(v,str) and v else None
def months_ago(d,n):
    y=d.year+(d.month-1-n)//12;m=(d.month-1-n)%12+1
    return date(y,m,min(d.day,monthrange(y,m)[1]))
def select(name,label,options,value):
    opts=''.join(f'<option value="{h(k)}" {"selected" if k==value else ""}>{h(v)}</option>' for k,v in options.items())
    return f'<label>{h(label)}<select name="{h(name)}">{opts}</select></label>'

def require_approver(conn,user):
    row=conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s AND is_active=TRUE',(user,)).fetchone()
    if not row:raise HTTPException(403,'有効な承認者のみ利用できます')

@router.get('/apply/approvals',response_class=HTMLResponse)
def approval_list(request:Request,status:str=Query('PENDING'),period:str=Query('3m'),kind:str=Query('all'),leave_type:str=Query('all'),approver:str=Query('all'),page:int=Query(1,ge=1,le=100000)):
    user=uid(request)
    if not user:return RedirectResponse('/auth/login',status_code=303)
    if status not in ('all',*STATUS) or period not in PERIOD or kind not in KIND or leave_type not in LEAVE:
        raise HTTPException(422,'検索条件が不正です')
    if kind!='leave':leave_type='all'
    with db() as conn:
        require_approver(conn,user)
        approvers=conn.execute('SELECT user_id,display_name FROM workflow_approvers WHERE is_active=TRUE ORDER BY display_name').fetchall()
        admin=is_admin(conn,user)
    allowed={a['user_id'] for a in approvers}
    if approver!='all' and approver not in allowed:raise HTTPException(422,'承認者が不正です')
    token=request.session.get('approval_csrf')
    if not isinstance(token,str):token=secrets.token_urlsafe(32);request.session['approval_csrf']=token
    since=None if period=='all' else months_ago(datetime.now(ZoneInfo('Asia/Tokyo')).date(),3 if period=='3m' else 12)
    sqls=[];params=[]
    for typ,table in REQUEST_TABLES.items():
        if kind not in ('all',typ):continue
        target,subtype,details=DETAILS[typ]
        where=[];args=[]
        if approver!='all':where.append('r.approver_user_id=%s');args.append(approver)
        if typ=='overtime':where.append('r.approver_user_id=%s');args.append(user)
        if status!='all':where.append('r.status=%s');args.append(status)
        if since:where.append('r.applied_at >= %s');args.append(since)
        if typ=='leave' and leave_type!='all':where.append('r.leave_type=%s');args.append(leave_type)
        sqls.append(f'''SELECT '{typ}'::text AS kind,r.request_id,r.applied_at,r.status,r.approval_deadline,r.decision_comment,
          r.applicant_user_id,r.approver_user_id,wu.display_name AS applicant_name,wa.display_name AS approver_name,
          {target} AS target_date,{subtype} AS subtype,{details} AS details
          FROM {table} r LEFT JOIN workflow_users wu ON wu.user_id=r.applicant_user_id
          LEFT JOIN workflow_approvers wa ON wa.user_id=r.approver_user_id
          WHERE {' AND '.join(where) if where else 'TRUE'}''')
        params.extend(args)
    union=' UNION ALL '.join(sqls)
    try:
        with db() as conn:
            total=conn.execute('SELECT count(*) AS n FROM ('+union+') q',params).fetchone()['n']
            rows=conn.execute('SELECT * FROM ('+union+') q ORDER BY applied_at DESC,kind,request_id DESC LIMIT %s OFFSET %s',[*params,20,(page-1)*20]).fetchall()
    except psycopg.Error as exc:raise HTTPException(503,'承認一覧を取得できませんでした') from exc
    bank_info=bank_names(rows)
    cards=[]
    for r in rows:
        typ=r['kind'];rid=r['request_id'];state=r['status']
        own=str(r['applicant_user_id'])==user
        can_act=(str(r['approver_user_id'])==user and
                 (not own if typ=='overtime' else (not own or admin)))
        form=''
        if state=='PENDING' and can_act:
            form=render_decision_form(
                action=f'/apply/approvals/{typ}/{rid}/decision',
                csrf_field='csrf_token',
                csrf_value=token,
                comment_label='コメント',
                comment_maxlength=2000,
                actions_class='actions',
                approve_button_class='btn primary',
                reject_button_class='btn secondary',
                confirm=True,
            )
        elif state in ('APPROVED','REJECTED') and can_act:
            form=f'''<form method="post" action="/apply/approvals/{typ}/{rid}/undo" onsubmit="return confirm('承認待ちに戻しますか？')"><input type="hidden" name="csrf_token" value="{h(token)}"><button class="btn secondary" type="submit">{h(STATUS[state])}を取り消す</button></form>'''
        elif state=='PENDING':
            note=('申請者本人による承認・却下はできません。' if typ=='overtime'
                  else '担当承認者のみ操作できます。本人承認は管理者のみ可能です。')
            form=f'<p class="note">{note}</p>'
        bg='background:#e5e7eb;' if state in ('REJECTED','WITHDRAWN') else 'background:white;'
        badge={'PENDING':'#2563eb','APPROVED':'#15803d','REJECTED':'#dc2626','WITHDRAWN':'#111827'}.get(state,'#111827')
        applied=r['applied_at'];applied=applied.astimezone(ZoneInfo('Asia/Tokyo')) if applied and applied.tzinfo else applied
        applied_text=applied.strftime('%Y/%m/%d %H:%M') if applied else ''
        if typ=='late_early':
            subtype_text=LATE_EARLY_TYPES.get(r['subtype'],r['subtype'])
            detail_text=r['details']
            extra=''
        elif typ=='bank':
            bank_name,branch_name=bank_info.get(rid,('',''))
            subtype_text=BANK_TARGETS.get(r['subtype'],r['subtype'])
            detail_text=str(r['details'] or '')
            for code,label in BANK_REASONS.items():
                detail_text=detail_text.replace('変更理由：'+code+' /','変更理由：'+label+' /',1)
            extra=f'<dt>銀行名</dt><dd>{h(bank_name)}</dd><dt>支店名</dt><dd>{h(branch_name)}</dd>'
        else:
            subtype_text=LEAVE.get(r['subtype'],r['subtype'])
            detail_text=r['details']
            extra=''
        css_state={'PENDING':'pending','APPROVED':'approved','REJECTED':'rejected','WITHDRAWN':'withdrawn'}.get(state,'pending')
        cards.append(f'''<article class="approval-card status-{css_state}"><div class="approval-head"><strong>{h(KIND[typ])} No.{h(rid)}</strong><span class="badge status-{css_state}">{h(STATUS.get(state,state))}</span></div><dl><dt>申請者</dt><dd>{h(r['applicant_name'] or r['applicant_user_id'])}</dd><dt>申請日時</dt><dd>{h(applied_text)}</dd><dt>承認者</dt><dd>{h(r['approver_name'] or r['approver_user_id'])}</dd><dt>対象日</dt><dd>{h(r['target_date'])}</dd><dt>区分</dt><dd>{h(subtype_text)}</dd><dt>内容</dt><dd>{h(detail_text)}</dd>{extra}<dt>承認期限</dt><dd>{h(r['approval_deadline'])}</dd><dt>コメント</dt><dd>{h(r['decision_comment'])}</dd></dl>{form}</article>''')
    filters=(select('status','ステータス',{'all':'すべて',**STATUS},status)+select('period','期間',PERIOD,period)+select('kind','申請種類',KIND,kind)+select('approver','承認者',{'all':'全承認者',**{a['user_id']:a['display_name'] for a in approvers}},approver)+select('leave_type','休暇種類',LEAVE,leave_type))
    pages=max(1,(total+19)//20)
    def link(p):return '/apply/approvals?'+urlencode(dict(status=status,period=period,kind=kind,leave_type=leave_type,approver=approver,page=p))
    nav=f'<p>検索結果：{total}件 / {page}ページ目（全{pages}ページ）</p>'
    if page>1:nav+=f'<a class="btn secondary" href="{h(link(page-1))}">前へ</a> '
    if page<pages:nav+=f'<a class="btn secondary" href="{h(link(page+1))}">次へ</a>'
    html=f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>承認一覧</title><link rel="stylesheet" href="/static/style.css"><style>.filters{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;align-items:end}}.filters label{{font-weight:700;display:block}}.filters select{{display:block;width:100%;margin-top:7px;padding:11px;border:1px solid #aab9c9;border-radius:9px;background:#fff;box-sizing:border-box}}.approval-list{{display:grid;gap:14px;margin-top:18px}}.approval-card{{padding:17px;background:#fff;border:1px solid #dbe5f1;border-radius:14px;overflow-wrap:anywhere}}.approval-card.status-rejected,.approval-card.status-withdrawn{{background:#e5e7eb;border-color:#cbd5e1}}.approval-head{{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}}.badge{{display:inline-block;padding:5px 12px;border-radius:20px;font-weight:700;background:#dbeafe;color:#1d4ed8}}.badge.status-approved{{background:#dcfce7;color:#166534}}.badge.status-rejected{{background:#fee2e2;color:#b91c1c}}.badge.status-withdrawn{{background:#fff;color:#111827}}.approval-card dl{{display:grid;grid-template-columns:110px minmax(0,1fr);gap:9px;margin:16px 0}}.approval-card dt{{color:#64748b}}.approval-card dd{{margin:0;overflow-wrap:anywhere;white-space:pre-wrap}}.approval-card .actions{{display:flex;gap:10px;flex-wrap:wrap;align-items:center}}.approval-card textarea{{display:block;width:100%;box-sizing:border-box;padding:11px;border:1px solid #aab9c9;border-radius:9px}}@media(max-width:480px){{.approval-card dl{{grid-template-columns:1fr;gap:4px}}.approval-card dd{{margin-bottom:8px}}}}</style></head><body><main class="page"><header class="header"><h1>承認一覧</h1><p>全承認者の申請を閲覧できます。承認操作は担当者のみ可能です。</p></header><section class="card"><form method="get" action="/apply/approvals"><div class="filters">{filters}</div><div class="actions"><button class="btn primary">検索</button><a class="btn secondary" href="/apply/approvals">条件をリセット</a></div></form></section><div class="approval-list">{''.join(cards) or '<p>該当する申請はありません。</p>'}</div><nav>{nav}</nav><div class="actions"><a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></main><script>(function(){{const kind=document.querySelector('[name="kind"]'),leave=document.querySelector('[name="leave_type"]');function sync(){{const show=kind.value==='leave';leave.closest('label').style.display=show?'':'none';leave.disabled=!show;if(!show)leave.value='all';}}kind.addEventListener('change',sync);sync();}})();</script></body></html>'''
    return HTMLResponse(html,headers={'Cache-Control':'no-store'})

def _check_csrf(request,token):
    expected=request.session.get('approval_csrf')
    if not isinstance(expected,str) or not secrets.compare_digest(expected,token):raise HTTPException(403,'確認トークンが無効です')

def _change(request,kind,request_id,new_status,comment,old_status):
    user=uid(request)
    if not user:raise HTTPException(401,'ログインが必要です')
    if kind not in REQUEST_TABLES:raise HTTPException(422,'申請種類が不正です')
    table=REQUEST_TABLES[kind];history=HISTORY[kind]
    try:
        with db() as conn:
            require_approver(conn,user)
            if kind=='overtime':
                applicant=conn.execute(
                    'SELECT applicant_user_id FROM overtime_requests WHERE request_id=%s',
                    (request_id,),
                ).fetchone()
                if not applicant:raise HTTPException(404,'申請が見つかりません')
                if str(applicant['applicant_user_id'])==user:
                    raise HTTPException(403,'申請者本人による承認・却下はできません')
            else:
                validate_self_decision(conn,kind,request_id,user)
            if new_status=='PENDING':
                row=conn.execute(f'''UPDATE {table} SET status='PENDING',decided_at=NULL,decision_comment=NULL,updated_at=CURRENT_TIMESTAMP
                  WHERE request_id=%s AND approver_user_id=%s AND status=%s RETURNING request_id''',(request_id,user,old_status)).fetchone()
            else:
                row=conn.execute(f'''UPDATE {table} SET status=%s,decided_at=CURRENT_TIMESTAMP,decision_comment=%s,updated_at=CURRENT_TIMESTAMP
                  WHERE request_id=%s AND approver_user_id=%s AND status='PENDING' RETURNING request_id''',(new_status,comment,request_id,user)).fetchone()
            if not row:raise HTTPException(409,'担当者ではないか、すでに処理済みです')
            action=('UNDO_'+old_status) if new_status=='PENDING' else new_status
            conn.execute(f'''INSERT INTO {history}(request_id,actor_user_id,action,old_status,new_status)
               VALUES(%s,%s,%s,%s,%s)''',(request_id,user,action,old_status,new_status))
    except psycopg.Error as exc:raise HTTPException(503,'承認情報の更新に失敗しました') from exc
    return RedirectResponse('/apply/approvals',status_code=303)

@router.post('/apply/approvals/{kind}/{request_id}/decision')
def decide(request:Request,kind:str,request_id:int,csrf_token:str=Form(...),decision:str=Form(...),comment:str=Form('')):
    _check_csrf(request,csrf_token)
    if decision not in ('APPROVED','REJECTED'):raise HTTPException(422,'承認または却下を選択してください')
    if len(comment)>2000:raise HTTPException(422,'コメントは2000文字以内です')
    return _change(request,kind,request_id,decision,comment.strip(),'PENDING')

@router.post('/apply/approvals/{kind}/{request_id}/undo')
def undo(request:Request,kind:str,request_id:int,csrf_token:str=Form(...)):
    _check_csrf(request,csrf_token)
    if kind not in REQUEST_TABLES:raise HTTPException(422,'申請種類が不正です')
    user=uid(request)
    if not user:raise HTTPException(401,'ログインが必要です')
    with db() as conn:
        row=conn.execute(f'SELECT status FROM {REQUEST_TABLES[kind]} WHERE request_id=%s AND approver_user_id=%s',(request_id,user)).fetchone()
    if not row or row['status'] not in ('APPROVED','REJECTED'):raise HTTPException(409,'取り消し可能な申請ではありません')
    return _change(request,kind,request_id,'PENDING','',row['status'])
