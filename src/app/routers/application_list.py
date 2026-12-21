"""Unified applicant request list: leave, address, name and commute."""
import os
import secrets
import json
from datetime import datetime, date
from calendar import monthrange
from html import escape
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, Query, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()
STATUS = {'PENDING':'申請中','APPROVED':'承認済み','REJECTED':'却下','WITHDRAWN':'取り下げ'}
KIND = {'all':'すべて','leave':'休暇申請','address':'住所変更申請','name':'氏名変更申請','commute':'通勤定期代変更届','bank':'給与・賞与振込口座届','late_early':'遅刻・早退届','holidaywork':'休日出勤申請'}
LEAVE = {'all':'すべて','paid':'有給休暇','summer':'夏季休暇','special':'特別休暇','absence':'欠勤'}
PERIOD = {'3m':'直近3か月','1y':'1年以内','all':'全期間'}
PAGE_SIZE = 20

def h(v): return escape(str(v if v is not None else ''),quote=True)
def months_ago(day,n):
    y=day.year+(day.month-1-n)//12
    m=(day.month-1-n)%12+1
    return date(y,m,min(day.day,monthrange(y,m)[1]))
def select_field(name,label,choices,value,attr=''):
    opts=''.join(f'<option value="{h(k)}" {"selected" if k==value else ""}>{h(v)}</option>' for k,v in choices.items())
    return f'<label {attr}>{h(label)}<select name="{h(name)}">{opts}</select></label>'

def commute_route_html(raw):
    # Render JSONB segments as cards.
    if isinstance(raw, str):
        try: raw=json.loads(raw)
        except (ValueError, TypeError): raw=[]
    if not isinstance(raw,list): return '<p class="route-empty">経路情報がありません。</p>'
    cards=[]
    for idx,segment in enumerate(raw):
        if not isinstance(segment,dict): continue
        line=str(segment.get('line') or '').strip()
        start=str(segment.get('from') or '').strip()
        end=str(segment.get('to') or '').strip()
        amt=segment.get('amount')
        try:
            from decimal import Decimal
            num=Decimal(str(amt or '0'))
            amount=f'{num:,.0f}円' if num==num.to_integral_value() else f'{num:,.2f}円'
            has_amount=num!=0
        except Exception:
            amount=h(amt);has_amount=bool(amt)
        if not (line or start or end or has_amount): continue
        label=str(segment.get('kind') or f'交通機関{idx+1}')
        route=f'{h(start or "出発地未入力")} <span class="route-arrow">→</span> {h(end or "到着地未入力")}'
        cards.append(f'''<div class="route-segment"><div class="route-segment-top"><span class="route-tag">{h(label)}</span><strong class="route-amount">{amount}</strong></div>
            <div class="route-line">{h(line or '交通機関未入力')}</div><div class="route-stations">{route}</div></div>''')
    return '<div class="route-segments">'+''.join(cards)+'</div>' if cards else '<p class="route-empty">経路情報がありません。</p>'

def fetch(uid,status,period,kind,leave_type,page):
    since=None if period=='all' else months_ago(datetime.now(ZoneInfo('Asia/Tokyo')).date(),3 if period=='3m' else 12)
    sqls=[]; params=[]
    defs={
      'leave':('leave_requests', 'r.leave_date', 'r.leave_type', 'r.leave_days', 'r.reason','NULL::jsonb'),
      'address':('address_requests','r.change_date','r.address_type','NULL::numeric','r.new_address','NULL::jsonb'),
      'name':('name_change_requests','r.change_date','NULL::text','NULL::numeric',"concat_ws(' → ', r.old_name, r.new_name) || CASE WHEN r.reason IS NOT NULL AND r.reason <> '' THEN ' / ' || r.reason ELSE '' END","NULL::jsonb"),
      'commute':('commute_requests','r.change_date','NULL::text','NULL::numeric',"r.residence || ' / ' || r.reason || ' / 合計 ' || r.total_amount::text || '円'",'r.segments'),
      'bank':('bank_requests','r.effective_date','r.transfer_target','NULL::numeric',"CASE r.change_reason WHEN 'new' THEN '新規登録' WHEN 'change' THEN '口座変更' ELSE 'その他' END || ' / 口座番号：***' || r.account_last4",'NULL::jsonb'),
    'late_early':('late_early_requests','r.target_date','r.request_type','NULL::numeric',"CONCAT(CASE r.request_type WHEN 'late' THEN '遅刻' ELSE '早退' END, ' / 所定：',to_char(r.scheduled_time,'HH24:MI'),' / 実際：',to_char(r.actual_time,'HH24:MI'),' / ',COALESCE(r.reason,''))",'NULL::jsonb'),
      'holidaywork':('holidaywork_requests','r.holiday_work_date','NULL::text','NULL::numeric',"CONCAT('勤務：',to_char(r.start_time,'HH24:MI'),'～',to_char(r.end_time,'HH24:MI'),' / 休憩：',r.break_minutes,'分 / 振替休日：',COALESCE(r.substitute_holiday::text,'なし'),' / 業務：',COALESCE(r.holiday_work_detail,''),' / 理由：',COALESCE(r.holiday_work_reason,''))",'NULL::jsonb'),
    }
    for typ,(table,target,subtype,days,details,segments) in defs.items():
        if kind not in ('all',typ): continue
        where=['r.applicant_user_id=%s']; args=[uid]
        if status!='all': where.append('r.status=%s');args.append(status)
        if since: where.append('r.applied_at >= %s');args.append(since)
        if typ=='leave' and kind=='leave' and leave_type!='all': where.append('r.leave_type=%s');args.append(leave_type)
        sqls.append(f'''SELECT '{typ}'::text kind,r.request_id,r.applied_at,r.approval_deadline,r.status,r.decision_comment,
          a.display_name approver_name,{target} target_date,{subtype} subtype,{days} leave_days,{details} details,{segments} segments
          FROM {table} r LEFT JOIN workflow_approvers a ON a.user_id=r.approver_user_id
          WHERE {' AND '.join(where)}''')
        params.extend(args)
    union=' UNION ALL '.join(sqls)
    try:
        with psycopg.connect(os.environ['DATABASE_URL'],row_factory=dict_row,connect_timeout=10) as conn:
            total=conn.execute('SELECT count(*) n FROM ('+union+') q',params).fetchone()['n']
            rows=conn.execute('SELECT * FROM ('+union+') q ORDER BY applied_at DESC,kind,request_id DESC LIMIT %s OFFSET %s',params+[PAGE_SIZE,(page-1)*PAGE_SIZE]).fetchall()
        return rows,total
    except psycopg.Error as e:
        raise HTTPException(503,'申請一覧を取得できませんでした。DBのテーブル構成を確認してください') from e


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
    with psycopg.connect(os.environ['DATABASE_URL'],row_factory=dict_row,connect_timeout=10) as conn:
        records=conn.execute(query,args).fetchall()
    output={}
    for record in records:
        try:
            payload=json.loads(cipher.decrypt(record['account_payload_encrypted'].encode('ascii')).decode('utf-8'))
            output[record['request_id']]=(str(payload.get('bank_name','')),str(payload.get('branch_code','')))
        except (InvalidToken,ValueError,TypeError,KeyError,UnicodeDecodeError,AttributeError) as exc:
            raise HTTPException(503,'銀行情報を表示できません。暗号化キーを確認してください') from exc
    return output

@router.get('/apply/my',response_class=HTMLResponse)
def my_requests(request:Request,status:str=Query('PENDING'),period:str=Query('3m'),kind:str=Query('all'),leave_type:str=Query('all'),page:int=Query(1,ge=1,le=100000)):
    uid=request.session.get('user_id')
    if not uid: return RedirectResponse('/auth/login',status_code=303)
    if status not in ('all',*STATUS) or period not in PERIOD or kind not in KIND or leave_type not in LEAVE:
        raise HTTPException(422,'検索条件が不正です')
    lt=leave_type if kind=='leave' else 'all'
    leave_csrf=request.session.get('withdraw_csrf')
    if not leave_csrf:
        leave_csrf=secrets.token_urlsafe(32);request.session['withdraw_csrf']=leave_csrf
    commute_csrf=request.session.get('commute_csrf')
    if not commute_csrf:
        commute_csrf=secrets.token_urlsafe(32);request.session['commute_csrf']=commute_csrf
    late_csrf=request.session.get('late_early_csrf')
    if not late_csrf:
        late_csrf=secrets.token_urlsafe(32);request.session['late_early_csrf']=late_csrf
    bank_csrf=request.session.get('bank_csrf')
    if not bank_csrf:
        bank_csrf=secrets.token_urlsafe(32);request.session['bank_csrf']=bank_csrf
    holiday_csrf=request.session.get('holidaywork_csrf')
    if not holiday_csrf:
        holiday_csrf=secrets.token_urlsafe(32);request.session['holidaywork_csrf']=holiday_csrf
    rows,total=fetch(str(uid),status,period,kind,lt,page)
    filters=(select_field('status','ステータス',{'all':'すべて',**STATUS},status)+
             select_field('period','期間（申請日時基準）',PERIOD,period)+
             select_field('kind','申請種類',KIND,kind)+
             select_field('leave_type','休暇種類',LEAVE,lt,'id="leave-type-field"'))
    bank_info=bank_display_fields(rows,str(uid),False)
    cards=[]
    for r in rows:
        typ=r['kind'];rid=r['request_id'];pending=r['status']=='PENDING'
        applied=r['applied_at']
        if applied and applied.tzinfo: applied=applied.astimezone(ZoneInfo('Asia/Tokyo'))
        when=applied.strftime('%Y/%m/%d %H:%M') if applied else ''
        if typ=='leave':
            fields=f'<dt>休暇日</dt><dd>{h(r["target_date"])}</dd><dt>休暇種類</dt><dd>{h(LEAVE.get(r["subtype"],r["subtype"]))}</dd><dt>日数</dt><dd>{h(r["leave_days"])}日</dd><dt>理由</dt><dd>{h(r["details"])}</dd>'
        elif typ=='address':
            fields=f'<dt>住所変更日</dt><dd>{h(r["target_date"])}</dd><dt>新住所</dt><dd>{h(r["details"])}</dd>'
        elif typ=='name':
            fields=f'<dt>氏名変更日</dt><dd>{h(r["target_date"])}</dd><dt>変更内容</dt><dd>{h(r["details"])}</dd>'
        elif typ=='late_early':
            fields=f'<dt>対象日</dt><dd>{h(r["target_date"])}</dd><dt>届出内容</dt><dd>{h(r["details"])}</dd>'
        elif typ=='holidaywork':
            fields=f'<dt>休日出勤日</dt><dd>{h(r["target_date"])}</dd><dt>申請内容</dt><dd>{h(r["details"])}</dd>'
        elif typ=='bank':
            bank_name,branch_code=bank_info.get(rid,('',''))
            targets={'salary':'給与','bonus':'賞与','both':'給与・賞与の両方'}
            fields=(f'<dt>変更適用日</dt><dd>{h(r["target_date"])}</dd>'
                    f'<dt>振込対象</dt><dd>{h(targets.get(r["subtype"],r["subtype"]))}</dd>'
                    f'<dt>変更内容</dt><dd>{h(r["details"])}</dd>')
            fields += f'<dt>銀行名</dt><dd>{h(bank_name)}</dd><dt>支店番号</dt><dd>{h(branch_code)}</dd>'
        else:
            fields=(f'<dt>変更日</dt><dd>{h(r["target_date"])}</dd>'
                    f'<dt>通勤経路</dt><dd>{commute_route_html(r["segments"])}</dd>'
                    f'<dt>申請内容</dt><dd>{h(r["details"])}</dd>')
        actions=''
        if pending:
            if typ=='leave':
                actions=(f'<a class="btn primary" href="/apply/leave/{rid}/edit">編集する</a>'
                  f'<form method="post" action="/apply/leave/{rid}/withdraw" onsubmit="return confirm(\'取り下げますか？\')">'
                  f'<input type="hidden" name="csrf_token" value="{h(leave_csrf)}"><button class="btn secondary">取り下げる</button></form>')
            elif typ=='commute':
                actions=(f'<a class="btn primary" href="/apply/commute/{rid}/edit">編集する</a>'
                  f'<form method="post" action="/apply/commute/{rid}/withdraw" onsubmit="return confirm(\'取り下げますか？\')">'
                  f'<input type="hidden" name="csrf" value="{h(commute_csrf)}"><button class="btn secondary">取り下げる</button></form>')
            elif typ=='late_early':
                actions=(f'<a class="btn primary" href="/apply/late-early/{rid}/edit">編集する</a>'
                    f'<form method="post" action="/apply/late-early/{rid}/withdraw" onsubmit="return confirm(\'取り下げますか？\')">'
                    f'<input type="hidden" name="csrf" value="{h(late_csrf)}"><button class="btn secondary">取り下げる</button></form>')
            elif typ=='holidaywork':
                actions=(f'<a class="btn primary" href="/apply/holidaywork/{rid}/edit">編集する</a>'
                    f'<form method="post" action="/apply/holidaywork/{rid}/withdraw" onsubmit="return confirm(\'取り下げますか？\')">'
                    f'<input type="hidden" name="csrf_token" value="{h(holiday_csrf)}"><button class="btn secondary">取り下げる</button></form>')
            elif typ=='bank':
                actions=(f'<a class="btn primary" href="/apply/bank/{rid}/edit">編集する</a>'
                  f'<form method="post" action="/apply/bank/{rid}/withdraw" onsubmit="return confirm(\'この口座届を取り下げますか？\')">'
                  f'<input type="hidden" name="csrf" value="{h(bank_csrf)}"><button class="btn secondary">取り下げる</button></form>')
            elif typ=='address':
                actions=f'<a class="btn primary" href="/apply/address/{rid}/edit">編集する</a>'
            elif typ=='name':
                actions=(f'<a class="btn primary" href="/apply/name-change/{rid}/edit">編集する</a>'
                    f'<form method="post" action="/apply/name-change/{rid}/withdraw" onsubmit="return confirm(\'取り下げますか？\')">'
                    f'<input type="hidden" name="csrf_token" value="{h(leave_csrf)}"><button class="btn secondary">取り下げる</button></form>')
        comment=f'<dt>承認者コメント</dt><dd>{h(r["decision_comment"])}</dd>' if r['decision_comment'] else ''
        cards.append(f'''<article class="request-card"><div class="request-head"><strong>{h(KIND[typ])}　申請番号：{rid}</strong><span class="badge">{h(STATUS.get(r['status'],r['status']))}</span></div>
          <dl><dt>申請日時</dt><dd>{h(when)}</dd>{fields}<dt>承認者</dt><dd>{h(r['approver_name'] or '氏名未登録')}</dd><dt>承認期限</dt><dd>{h(r['approval_deadline'])}</dd>{comment}</dl><div class="actions">{actions}</div></article>''')
    pages=max(1,(total+PAGE_SIZE-1)//PAGE_SIZE)
    def link(n):return '/apply/my?'+urlencode({'status':status,'period':period,'kind':kind,'leave_type':lt,'page':n})
    pager=f'<p>検索結果：{total}件 / {page}ページ目（全{pages}ページ）</p>'
    if page>1:pager+=f'<a class="btn secondary" href="{h(link(page-1))}">前へ</a>'
    if page<pages:pager+=f'<a class="btn secondary" href="{h(link(page+1))}">次へ</a>'
    html=f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>自分の申請一覧</title><link rel="stylesheet" href="/static/style.css"><style>
    .filters{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;align-items:end}}.filters label{{font-weight:700;display:block}}.filters select{{display:block;width:100%;margin-top:7px;padding:11px;border:1px solid #aab9c9;border-radius:9px;background:#fff}}.request-list{{display:grid;gap:14px;margin-top:18px}}.request-card{{padding:17px;background:#fff;border:1px solid #dbe5f1;border-radius:14px;overflow-wrap:anywhere}}.request-head{{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}}.badge{{background:#e8f2ff;color:#174c83;padding:5px 12px;border-radius:20px}}.request-card dl{{display:grid;grid-template-columns:110px minmax(0,1fr);gap:9px;margin:16px 0}}.request-card dt{{color:#64748b}}.request-card dd{{margin:0;overflow-wrap:anywhere;white-space:pre-wrap}}.request-card .actions{{display:flex;gap:10px;flex-wrap:wrap;align-items:center}}.route-segments{{display:grid;gap:10px;margin:3px 0}}.route-segment{{background:#f6f9fe;border:1px solid #dbe7f6;border-radius:11px;padding:12px 14px}}.route-segment-top{{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}}.route-tag{{display:inline-block;background:#e4effe;color:#17518b;border-radius:16px;padding:4px 10px;font-size:.85rem;font-weight:700}}.route-amount{{color:#164c80;font-size:1.05rem}}.route-line{{font-weight:700;margin-top:9px}}.route-stations{{margin-top:5px;line-height:1.5}}.route-arrow{{color:#2474b7;font-weight:800;padding:0 6px}}.route-empty{{color:#697586;margin:5px 0}}.empty{{padding:25px;text-align:center;background:#fff;border-radius:12px}}@media(max-width:480px){{.request-card dl{{grid-template-columns:1fr;gap:4px}}.request-card dd{{margin-bottom:8px}}}}</style></head>
    <body><main class="page"><header class="header"><h1>自分の申請一覧</h1></header><section class="card"><form action="/apply/my" method="get"><div class="filters">{filters}</div><div class="actions"><button class="btn primary">検索</button><a class="btn secondary" href="/apply/my">条件をリセット</a></div></form></section>
    <div class="request-list">{''.join(cards) or '<p class="empty">条件に一致する申請はありません。</p>'}</div><nav>{pager}</nav><div class="actions"><a class="btn primary" href="/apply/leave">新しく休暇申請する</a><a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></main>
    <script>(function(){{const kind=document.querySelector('select[name="kind"]');const leave=document.querySelector('select[name="leave_type"]');const box=document.getElementById('leave-type-field');function update(){{const show=kind.value==='leave';box.hidden=!show;box.style.display=show?'':'none';leave.disabled=!show;if(!show)leave.value='all';}}kind.addEventListener('change',update);update();}})();</script></body></html>'''
    return HTMLResponse(html,headers={'Cache-Control':'no-store'})
