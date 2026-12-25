"""申請者本人の統合申請一覧。ステータス別の配色を統一。"""
import os
import json
import secrets
from html import escape
from datetime import datetime, date
from calendar import monthrange
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, Query, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from app.core.database import connect

router = APIRouter()
STATUS = {'PENDING':'申請中','APPROVED':'承認済み','REJECTED':'却下','WITHDRAWN':'取り下げ済み'}
KIND = {'all':'すべて','leave':'休暇申請','address':'住所変更申請','name':'氏名変更申請','commute':'通勤定期代変更届','bank':'給与・賞与振込口座届','late_early':'遅刻・早退届','holidaywork':'休日出勤申請','overtime':'残業届'}
LEAVE = {'all':'すべて','paid':'有給休暇','summer':'夏季休暇','special':'特別休暇','absence':'欠勤'}
PERIOD = {'3m':'直近3か月','1y':'1年以内','all':'全期間'}
PAGE_SIZE = 20

def h(value):
    return escape(str(value if value is not None else ''), quote=True)

def months_ago(day, n):
    y = day.year + (day.month - 1 - n) // 12
    m = (day.month - 1 - n) % 12 + 1
    return date(y, m, min(day.day, monthrange(y, m)[1]))

def select_field(name, label, choices, selected, attr=''):
    options = ''.join(f'<option value="{h(k)}" {"selected" if k == selected else ""}>{h(v)}</option>' for k,v in choices.items())
    return f'<label {attr}>{h(label)}<select name="{h(name)}">{options}</select></label>'

def commute_route_html(raw):
    if isinstance(raw, str):
        try: raw = json.loads(raw)
        except (ValueError, TypeError): raw = []
    if not isinstance(raw, list): return '<p>経路情報がありません。</p>'
    cards = []
    for idx, segment in enumerate(raw):
        if not isinstance(segment, dict): continue
        line = segment.get('line') or ''
        start = segment.get('from') or ''
        end = segment.get('to') or ''
        amount = segment.get('amount') or ''
        if not any((line,start,end,amount)): continue
        cards.append(f'<div class="route-segment"><strong>{h(segment.get("kind") or f"交通機関{idx+1}")}</strong>　{h(line)}　{h(start)} → {h(end)}　{h(amount)}円</div>')
    return ''.join(cards) or '<p>経路情報がありません。</p>'

def fetch(uid, status, period, kind, leave_type, page):
    since = None if period == 'all' else months_ago(datetime.now(ZoneInfo('Asia/Tokyo')).date(), 3 if period == '3m' else 12)
    definitions = {
      'leave': ('leave_requests','r.leave_date','r.leave_type','r.leave_days','r.reason','NULL::jsonb'),
      'address': ('address_requests','r.change_date','r.address_type','NULL::numeric','r.new_address','NULL::jsonb'),
      'name': ('name_change_requests','r.change_date','NULL::text','NULL::numeric',"concat_ws(' → ',r.old_name,r.new_name) || CASE WHEN r.reason IS NOT NULL AND r.reason <> '' THEN ' / ' || r.reason ELSE '' END",'NULL::jsonb'),
      'commute': ('commute_requests','r.change_date','NULL::text','NULL::numeric',"r.residence || ' / ' || r.reason || ' / 合計 ' || r.total_amount::text || '円'",'r.segments'),
      'bank': ('bank_requests','r.effective_date','r.transfer_target','NULL::numeric',"CASE r.change_reason WHEN 'new' THEN '新規登録' WHEN 'change' THEN '口座変更' ELSE 'その他' END || ' / 口座番号：***' || r.account_last4",'NULL::jsonb'),
      'late_early': ('late_early_requests','r.target_date','r.request_type','NULL::numeric',"CONCAT(CASE r.request_type WHEN 'late' THEN '遅刻' ELSE '早退' END,' / 所定：',to_char(r.scheduled_time,'HH24:MI'),' / 実際：',to_char(r.actual_time,'HH24:MI'),' / ',COALESCE(r.reason,''))",'NULL::jsonb'),
      'holidaywork': ('holidaywork_requests','r.holiday_work_date','NULL::text','NULL::numeric',"CONCAT('勤務：',to_char(r.start_time,'HH24:MI'),'～',to_char(r.end_time,'HH24:MI'),' / 休憩：',r.break_minutes,'分 / 振替休日：',COALESCE(r.substitute_holiday::text,'なし'),' / 業務：',COALESCE(r.holiday_work_detail,''),' / 理由：',COALESCE(r.holiday_work_reason,''))",'NULL::jsonb'),
      'overtime': ('overtime_requests','r.overtime_date','NULL::text','NULL::numeric',"CONCAT('開始：',to_char(r.start_time,'HH24:MI'),' / 終了：',COALESCE(to_char(r.end_time,'HH24:MI'),'未入力'),' / 業務内容：',r.work_description,' / 残業理由：',r.overtime_reason)",'NULL::jsonb'),
    }
    parts, params = [], []
    for typ,(table,target,subtype,days,details,segments) in definitions.items():
        if kind not in ('all',typ): continue
        where = ['r.applicant_user_id=%s']; args = [uid]
        if status != 'all': where.append('r.status=%s'); args.append(status)
        if since: where.append('r.applied_at >= %s'); args.append(since)
        if typ == 'leave' and kind == 'leave' and leave_type != 'all': where.append('r.leave_type=%s'); args.append(leave_type)
        parts.append(f'''SELECT '{typ}'::text AS kind,r.request_id,r.applied_at,r.approval_deadline,r.status,r.decision_comment,
            a.display_name AS approver_name,{target} AS target_date,{subtype} AS subtype,{days} AS leave_days,
            {details} AS details,{segments} AS segments FROM {table} r
            LEFT JOIN workflow_approvers a ON a.user_id=r.approver_user_id WHERE {' AND '.join(where)}''')
        params.extend(args)
    union = ' UNION ALL '.join(parts)
    try:
        with connect(os.environ['DATABASE_URL'], row_factory=dict_row, connect_timeout=10) as conn:
            total = conn.execute('SELECT count(*) AS n FROM ('+union+') q',params).fetchone()['n']
            rows = conn.execute('SELECT * FROM ('+union+') q ORDER BY applied_at DESC,kind,request_id DESC LIMIT %s OFFSET %s',params+[PAGE_SIZE,(page-1)*PAGE_SIZE]).fetchall()
        return rows,total
    except psycopg.Error as exc:
        raise HTTPException(503,'申請一覧を取得できませんでした。DBのテーブル構成を確認してください') from exc

def bank_display_fields(rows, uid):
    ids = [int(r['request_id']) for r in rows if r['kind']=='bank']
    if not ids: return {}
    from cryptography.fernet import Fernet, InvalidToken
    secret = os.getenv('BANK_FERNET_KEY')
    if not secret: raise HTTPException(503,'BANK_FERNET_KEYが未設定です')
    try: cipher = Fernet(secret.encode('ascii'))
    except (ValueError, TypeError) as exc: raise HTTPException(503,'暗号化キーが不正です') from exc
    with connect(os.environ['DATABASE_URL'],row_factory=dict_row,connect_timeout=10) as conn:
        records = conn.execute('SELECT request_id,account_payload_encrypted FROM bank_requests WHERE request_id=ANY(%s) AND applicant_user_id=%s',[ids,uid]).fetchall()
    output = {}
    for record in records:
        try:
            payload = json.loads(cipher.decrypt(record['account_payload_encrypted'].encode('ascii')).decode('utf-8'))
            output[record['request_id']] = (str(payload.get('bank_name','')),str(payload.get('branch_code','')))
        except (InvalidToken,ValueError,TypeError,KeyError,UnicodeDecodeError,AttributeError) as exc:
            raise HTTPException(503,'銀行情報を表示できません。暗号化キーを確認してください') from exc
    return output

def csrf(request, key):
    value = request.session.get(key)
    if not value:
        value = secrets.token_urlsafe(32)
        request.session[key] = value
    return value

@router.get('/apply/my',response_class=HTMLResponse)
def my_requests(request:Request,status:str=Query('PENDING'),period:str=Query('3m'),kind:str=Query('all'),leave_type:str=Query('all'),page:int=Query(1,ge=1,le=100000)):
    uid = request.session.get('user_id')
    if not uid: return RedirectResponse('/auth/login',status_code=303)
    if status not in ('all',*STATUS) or period not in PERIOD or kind not in KIND or leave_type not in LEAVE:
        raise HTTPException(422,'検索条件が不正です')
    tokens = {key:csrf(request,key) for key in ('withdraw_csrf','commute_csrf','late_early_csrf','bank_csrf','holidaywork_csrf','overtime_csrf')}
    lt = leave_type if kind=='leave' else 'all'
    rows,total = fetch(str(uid),status,period,kind,lt,page)
    bank_info = bank_display_fields(rows,str(uid))
    filters = (select_field('status','ステータス',{'all':'すべて',**STATUS},status)+select_field('period','期間（申請日時基準）',PERIOD,period)+select_field('kind','申請種類',KIND,kind)+select_field('leave_type','休暇種類',LEAVE,lt,'id="leave-type-field"'))
    cards=[]
    for r in rows:
        typ,rid,state = r['kind'],r['request_id'],r['status']
        applied=r['applied_at']
        if applied and applied.tzinfo: applied=applied.astimezone(ZoneInfo('Asia/Tokyo'))
        when=applied.strftime('%Y/%m/%d %H:%M') if applied else ''
        if typ=='leave':
            fields=f'<dt>休暇日</dt><dd>{h(r["target_date"])}</dd><dt>休暇種類</dt><dd>{h(LEAVE.get(r["subtype"],r["subtype"]))}</dd><dt>日数</dt><dd>{h(r["leave_days"])}日</dd><dt>理由</dt><dd>{h(r["details"])}</dd>'
        elif typ=='address': fields=f'<dt>住所変更日</dt><dd>{h(r["target_date"])}</dd><dt>新住所</dt><dd>{h(r["details"])}</dd>'
        elif typ=='name': fields=f'<dt>氏名変更日</dt><dd>{h(r["target_date"])}</dd><dt>変更内容</dt><dd>{h(r["details"])}</dd>'
        elif typ=='late_early': fields=f'<dt>対象日</dt><dd>{h(r["target_date"])}</dd><dt>届出内容</dt><dd>{h(r["details"])}</dd>'
        elif typ=='holidaywork': fields=f'<dt>休日出勤日</dt><dd>{h(r["target_date"])}</dd><dt>申請内容</dt><dd>{h(r["details"])}</dd>'
        elif typ=='overtime': fields=f'<dt>残業日</dt><dd>{h(r["target_date"])}</dd><dt>申請内容</dt><dd>{h(r["details"])}</dd>'
        elif typ=='bank':
            bank_name,branch_code=bank_info.get(rid,('',''))
            targets={'salary':'給与','bonus':'賞与','both':'給与・賞与の両方'}
            fields=f'<dt>変更適用日</dt><dd>{h(r["target_date"])}</dd><dt>振込対象</dt><dd>{h(targets.get(r["subtype"],r["subtype"]))}</dd><dt>変更内容</dt><dd>{h(r["details"])}</dd><dt>銀行名</dt><dd>{h(bank_name)}</dd><dt>支店番号</dt><dd>{h(branch_code)}</dd>'
        else: fields=f'<dt>変更日</dt><dd>{h(r["target_date"])}</dd><dt>通勤経路</dt><dd>{commute_route_html(r["segments"])}</dd><dt>申請内容</dt><dd>{h(r["details"])}</dd>'
        actions=''
        if state=='PENDING':
            if typ=='overtime':
                withdraw,key,field='/apply/overtime','overtime_csrf','csrf_token'
                actions=(f'<a class="btn primary" href="/apply/overtime/{rid}/edit">編集する</a>'
                         f'<form method="post" action="{withdraw}/{rid}/withdraw" onsubmit="return confirm(\'取り下げますか？\')">'
                         f'<input type="hidden" name="{field}" value="{h(tokens[key])}"><button class="btn secondary">取り下げる</button></form>')
            elif typ=='leave': edit,withdraw,key,field='/apply/leave','/apply/leave','withdraw_csrf','csrf_token'
            elif typ=='name': edit,withdraw,key,field='/apply/name-change','/apply/name-change','withdraw_csrf','csrf_token'
            elif typ=='address': edit,withdraw,key,field='/apply/address','/apply/address','withdraw_csrf','csrf_token'
            elif typ=='commute': edit,withdraw,key,field='/apply/commute','/apply/commute','commute_csrf','csrf'
            elif typ=='late_early': edit,withdraw,key,field='/apply/late-early','/apply/late-early','late_early_csrf','csrf'
            elif typ=='bank': edit,withdraw,key,field='/apply/bank','/apply/bank','bank_csrf','csrf'
            elif typ=='holidaywork': edit,withdraw,key,field='/apply/holidaywork','/apply/holidaywork','holidaywork_csrf','csrf_token'
            if typ!='overtime':
                actions=(f'<a class="btn primary" href="{edit}/{rid}/edit">編集する</a>'
                         f'<form method="post" action="{withdraw}/{rid}/withdraw" onsubmit="return confirm(\'取り下げますか？\')">'
                         f'<input type="hidden" name="{field}" value="{h(tokens[key])}"><button class="btn secondary">取り下げる</button></form>')
        comment=f'<dt>承認者コメント</dt><dd>{h(r["decision_comment"])}</dd>' if r['decision_comment'] else ''
        css_state={'PENDING':'pending','APPROVED':'approved','REJECTED':'rejected','WITHDRAWN':'withdrawn'}.get(state,'pending')
        cards.append(f'''<article class="request-card status-{css_state}"><div class="request-head"><strong>{h(KIND[typ])}　申請番号：{h(rid)}</strong><span class="badge status-{css_state}">{h(STATUS.get(state,state))}</span></div><dl><dt>申請日時</dt><dd>{h(when)}</dd>{fields}<dt>承認者</dt><dd>{h(r['approver_name'] or '氏名未登録')}</dd><dt>承認期限</dt><dd>{h(r['approval_deadline'])}</dd>{comment}</dl><div class="actions">{actions}</div></article>''')
    pages=max(1,(total+PAGE_SIZE-1)//PAGE_SIZE)
    def link(n): return '/apply/my?'+urlencode({'status':status,'period':period,'kind':kind,'leave_type':lt,'page':n})
    pager=f'<p>検索結果：{total}件 / {page}ページ目（全{pages}ページ）</p>'
    if page>1: pager+=f'<a class="btn secondary" href="{h(link(page-1))}">前へ</a>'
    if page<pages: pager+=f'<a class="btn secondary" href="{h(link(page+1))}">次へ</a>'
    create_routes = {
        'leave': '/apply/leave',
        'address': '/apply/address',
        'name': '/apply/name-change',
        'commute': '/apply/commute',
        'bank': '/apply/bank',
        'late_early': '/apply/late-early/new',
        'holidaywork': '/apply/holidaywork',
        'overtime': '/apply/overtime',
    }
    create_kind = kind if kind in create_routes else 'leave'
    create_url = create_routes[create_kind]
    create_label = ('新しく休暇申請する' if create_kind == 'leave'
                    else f'新しく{KIND[create_kind]}を申請する')
    html=f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>自分の申請一覧</title><link rel="stylesheet" href="/static/style.css"><style>
    .filters{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;align-items:end}}.filters label{{font-weight:700;display:block}}.filters select{{display:block;width:100%;margin-top:7px;padding:11px;border:1px solid #aab9c9;border-radius:9px;background:#fff}}
    .request-list{{display:grid;gap:14px;margin-top:18px}}.request-card{{padding:17px;background:#fff;border:1px solid #dbe5f1;border-radius:14px;overflow-wrap:anywhere}}
    .request-card.status-rejected,.request-card.status-withdrawn{{background:#e5e7eb;border-color:#cbd5e1}}
    .request-head{{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}}
    .badge{{display:inline-block;padding:5px 12px;border-radius:20px;font-weight:700;background:#dbeafe;color:#1d4ed8}}
    .badge.status-approved{{background:#dcfce7;color:#166534}}.badge.status-rejected{{background:#fee2e2;color:#b91c1c}}.badge.status-withdrawn{{background:#fff;color:#111827}}
    .request-card dl{{display:grid;grid-template-columns:110px minmax(0,1fr);gap:9px;margin:16px 0}}.request-card dt{{color:#64748b}}.request-card dd{{margin:0;overflow-wrap:anywhere;white-space:pre-wrap}}.request-card .actions{{display:flex;gap:10px;flex-wrap:wrap;align-items:center}}.route-segment{{background:#f6f9fe;border:1px solid #dbe7f6;border-radius:11px;padding:12px;margin:6px 0}}.empty{{padding:25px;text-align:center;background:#fff;border-radius:12px}}@media(max-width:480px){{.request-card dl{{grid-template-columns:1fr;gap:4px}}.request-card dd{{margin-bottom:8px}}}}
    </style></head><body><main class="page"><header class="header"><h1>自分の申請一覧</h1></header><section class="card"><form action="/apply/my" method="get"><div class="filters">{filters}</div><div class="actions"><button class="btn primary">検索</button><a class="btn secondary" href="/apply/my">条件をリセット</a></div></form></section><div class="request-list">{''.join(cards) or '<p class="empty">条件に一致する申請はありません。</p>'}</div><nav>{pager}</nav><div class="actions"><a class="btn primary" href="{h(create_url)}">{h(create_label)}</a><a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></main><script>(function(){{const kind=document.querySelector('select[name="kind"]');const leave=document.querySelector('select[name="leave_type"]');const box=document.getElementById('leave-type-field');function update(){{const show=kind.value==='leave';box.hidden=!show;box.style.display=show?'':'none';leave.disabled=!show;if(!show)leave.value='all';}}kind.addEventListener('change',update);update();}})();</script></body></html>'''
    return HTMLResponse(html,headers={'Cache-Control':'no-store'})
