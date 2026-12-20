"""承認者向け統合一覧。休暇の承認・却下処理は従来通り。"""
import logging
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
from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()
log = logging.getLogger(__name__)
PAGE_SIZE = 20
STATUS = {'PENDING':'承認待ち','APPROVED':'承認済み','REJECTED':'却下','WITHDRAWN':'取り下げ'}
KIND = {'all':'すべて','leave':'休暇申請','address':'住所変更申請','name':'氏名変更申請','commute':'通勤定期代変更届'}
LEAVE = {'all':'すべて','paid':'有給休暇','summer':'夏季休暇','special':'特別休暇','absence':'欠勤'}
PERIOD = {'3m':'直近3か月','1y':'1年以内','all':'全期間'}

def h(v):
    return escape(str(v if v is not None else ''), quote=True)

def get_user(request):
    u = request.session.get('user_id')
    return u if isinstance(u, str) and u else None

def connect():
    url = os.getenv('DATABASE_URL')
    if not url:
        raise HTTPException(503, 'DATABASE_URLが未設定です')
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=10)

def months_ago(d, n):
    y = d.year + (d.month-1-n)//12
    m = (d.month-1-n)%12+1
    return date(y,m,min(d.day,monthrange(y,m)[1]))

def select_field(name, label, options, current, extra=''):
    opts = ''.join(f'<option value="{h(k)}" {"selected" if k == current else ""}>{h(v)}</option>' for k,v in options.items())
    return f'<label {extra}>{h(label)}<select name="{h(name)}">{opts}</select></label>'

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

@router.get('/apply/approvals', response_class=HTMLResponse)
def approval_list(request: Request, status: str = Query('PENDING'), period: str = Query('3m'),
                  kind: str = Query('all'), leave_type: str = Query('all'), approver: str = Query('all'), page: int = Query(1, ge=1, le=100000)):
    user = get_user(request)
    if not user:
        return RedirectResponse('/auth/login', status_code=303)
    if status not in ('all',*STATUS) or period not in PERIOD or kind not in KIND or leave_type not in LEAVE:
        raise HTTPException(422, '検索条件が不正です')
    leave_type = leave_type if kind == 'leave' else 'all'
    # 閲覧権限はサーバー側で承認者マスタから判定する。
    try:
        with connect() as conn:
            approvers = conn.execute('SELECT user_id, display_name FROM workflow_approvers ORDER BY display_name').fetchall()
    except psycopg.Error as exc:
        raise HTTPException(503, '承認者マスタを取得できませんでした') from exc
    allowed = {a['user_id'] for a in approvers}
    if user not in allowed:
        raise HTTPException(403, '承認者のみ閲覧できます')
    if approver != 'all' and approver not in allowed:
        raise HTTPException(422, '承認者の指定が不正です')
    token = request.session.get('approval_csrf')
    if not isinstance(token, str):
        token = secrets.token_urlsafe(32)
        request.session['approval_csrf'] = token
    since = None if period == 'all' else months_ago(datetime.now(ZoneInfo('Asia/Tokyo')).date(), 3 if period == '3m' else 12)
    sqls, params = [], []
    for table, typ in (('leave_requests','leave'),('address_requests','address'),('name_change_requests','name'),('commute_requests','commute')):
        if kind not in ('all',typ):
            continue
        where = []
        args = []
        if approver != 'all':
            where.append('r.approver_user_id = %s'); args.append(approver)
        if status != 'all':
            where.append('r.status = %s'); args.append(status)
        if since:
            where.append('r.applied_at >= %s'); args.append(since)
        if typ == 'leave' and kind == 'leave' and leave_type != 'all':
            where.append('r.leave_type = %s'); args.append(leave_type)
        details = ('r.leave_type AS subtype, r.leave_date AS target_date, r.leave_days, r.reason AS details' if typ == 'leave' else
                   'r.address_type AS subtype, r.change_date AS target_date, NULL::numeric AS leave_days, r.new_address AS details' if typ == 'address' else
                   "NULL::text AS subtype, r.change_date AS target_date, NULL::numeric AS leave_days, CONCAT(r.old_name, ' → ', r.new_name, CASE WHEN COALESCE(r.reason,'') <> '' THEN ' / ' || r.reason ELSE '' END) AS details" if typ == 'name' else
                   "NULL::text AS subtype, r.change_date AS target_date, NULL::numeric AS leave_days, r.residence || ' / ' || r.reason || ' / 合計 ' || r.total_amount::text || '円' AS details")
        sqls.append(f'''SELECT '{typ}'::text AS kind, r.request_id, r.applied_at, r.status,
            r.approval_deadline, r.decision_comment, r.approver_user_id,
            wa.display_name AS approver_name, wu.display_name AS applicant_name, {details}, {'r.segments' if typ == 'commute' else 'NULL::jsonb'} AS segments
            FROM {table} r LEFT JOIN workflow_users wu ON wu.user_id = r.applicant_user_id
            LEFT JOIN workflow_approvers wa ON wa.user_id = r.approver_user_id
            WHERE {' AND '.join(where) if where else 'TRUE'}''')
        params.extend(args)
    union = ' UNION ALL '.join(sqls)
    try:
        with connect() as conn:
            total = conn.execute('SELECT count(*) AS n FROM ('+union+') q', params).fetchone()['n']
            rows = conn.execute('SELECT * FROM ('+union+') q ORDER BY applied_at DESC, kind, request_id DESC LIMIT %s OFFSET %s',
                                [*params,PAGE_SIZE,(page-1)*PAGE_SIZE]).fetchall()
    except psycopg.Error as exc:
        log.exception('承認一覧DB取得エラー')
        raise HTTPException(503, '申請一覧を取得できませんでした') from exc
    filters = (select_field('status','ステータス',{'all':'すべて',**STATUS},status)+
               select_field('period','期間（申請日時基準）',PERIOD,period)+
               select_field('kind','申請種類',KIND,kind)+
               select_field('approver','承認者',{'all':'全承認者',**{a['user_id']:a['display_name'] for a in approvers}},approver)+
               select_field('leave_type','休暇種類',LEAVE,leave_type,'id="leave-type-field"'))
    cards = []
    for r in rows:
        is_leave = r['kind'] == 'leave'
        applied = r['applied_at']
        if applied and applied.tzinfo:
            applied = applied.astimezone(ZoneInfo('Asia/Tokyo'))
        applied_text = applied.strftime('%Y/%m/%d %H:%M') if applied else ''
        if is_leave:
            details = (f'<dt>休暇種類</dt><dd>{h(LEAVE.get(r["subtype"],r["subtype"]))}</dd>'
                       f'<dt>休暇日</dt><dd>{h(r["target_date"])}</dd>'
                       f'<dt>休暇日数</dt><dd>{h(r["leave_days"])}日</dd>'
                       f'<dt>理由</dt><dd>{h(r["details"])}</dd>')
        elif r['kind'] == 'commute':
            details = (f'<dt>変更日</dt><dd>{h(r["target_date"])}</dd>'
                       f'<dt>通勤経路</dt><dd>{commute_route_html(r["segments"])}</dd>'
                       f'<dt>申請内容</dt><dd>{h(r["details"])}</dd>')
        elif r['kind'] == 'name':
            details = (f'<dt>氏名変更日</dt><dd>{h(r["target_date"])}</dd>'
                       f'<dt>変更内容・理由</dt><dd>{h(r["details"])}</dd>')
        else:
            labels = {'own':'持ち家','rent':'賃貸','parent':'親元','company_house':'社宅','company_contract':'会社契約'}
            details = (f'<dt>住所変更日</dt><dd>{h(r["target_date"])}</dd>'
                       f'<dt>住所形態</dt><dd>{h(labels.get(r["subtype"],r["subtype"]))}</dd>'
                       f'<dt>新住所</dt><dd>{h(r["details"])}</dd>')
        if r['status'] == 'PENDING' and r['approver_user_id'] == user:
            action = f'''<form method="post" action="/apply/approvals/{r['kind']}/{r['request_id']}/decision"
              onsubmit="return confirm('この内容で確定しますか？');">
              <input type="hidden" name="csrf_token" value="{h(token)}">
              <label>承認・却下コメント（任意）<textarea name="comment" maxlength="2000" rows="3"></textarea></label>
              <div class="actions"><button class="btn primary" type="submit" name="decision" value="APPROVED">承認</button>
              <button class="btn secondary" type="submit" name="decision" value="REJECTED">却下</button></div></form>'''
        elif r['status'] == 'PENDING':
            action = '<p class="note">担当承認者のみ承認・却下できます。</p>'
        else:
            action = f'<p class="note">処理結果：{h(STATUS.get(r["status"],r["status"]))}　{h(r["decision_comment"])}</p>'
        cards.append(f'''<article class="approval-card"><div class="card-head">
          <strong>{h(KIND[r['kind']])}　申請番号：{h(r['request_id'])}</strong>
          <span class="badge">{h(STATUS.get(r['status'],r['status']))}</span></div>
          <dl><dt>申請者</dt><dd>{h(r['applicant_name'] or '氏名未登録')}</dd>
          <dt>申請日時</dt><dd>{h(applied_text)}</dd>
          <dt>承認者</dt><dd>{h(r['approver_name'] or '氏名未登録')}</dd>{details}
          <dt>承認期限</dt><dd>{h(r['approval_deadline'])}</dd></dl>{action}</article>''')
    pages = max(1,(total+PAGE_SIZE-1)//PAGE_SIZE)
    def page_url(p):
        return '/apply/approvals?' + urlencode({'status':status,'period':period,'kind':kind,'leave_type':leave_type,'approver':approver,'page':p})
    nav = f'<p>検索結果：{total}件 / {page}ページ目（全{pages}ページ）</p>'
    if page > 1:
        nav += f'<a class="btn secondary" href="{h(page_url(page-1))}">前へ</a> '
    if page < pages:
        nav += f'<a class="btn secondary" href="{h(page_url(page+1))}">次へ</a>'
    html = f'''<!doctype html><html lang="ja"><head><meta charset="utf-8">
      <meta name="viewport" content="width=device-width,initial-scale=1"><title>承認待ち一覧</title>
      <link rel="stylesheet" href="/static/style.css"><style>
      .filters{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}}
      .filters label{{display:block;font-weight:700}}.filters select{{display:block;width:100%;margin-top:7px;padding:11px;border:1px solid #aab9c9;border-radius:9px;background:#fff}}
      .approval-list{{display:grid;gap:14px;margin-top:18px}}
      .approval-card{{background:#fff;border:1px solid #dbe5f1;border-radius:14px;padding:18px;overflow-wrap:anywhere}}
      .card-head{{display:flex;justify-content:space-between;flex-wrap:wrap;gap:10px}}
      .badge{{background:#e8f2ff;color:#174c83;border-radius:20px;padding:5px 12px}}
      .approval-card dl{{display:grid;grid-template-columns:110px minmax(0,1fr);gap:9px}}
      .approval-card dt{{color:#64748b}}.approval-card dd{{margin:0;overflow-wrap:anywhere;white-space:pre-wrap}}
      .approval-card textarea{{display:block;width:100%;box-sizing:border-box;padding:10px;border:1px solid #aab9c9;border-radius:9px;margin:7px 0}}
      .approval-card label{{display:block;font-weight:700}}
      .route-segments{{display:grid;gap:10px;margin:3px 0}}.route-segment{{background:#f6f9fe;border:1px solid #dbe7f6;border-radius:11px;padding:12px 14px}}.route-segment-top{{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}}.route-tag{{display:inline-block;background:#e4effe;color:#17518b;border-radius:16px;padding:4px 10px;font-size:.85rem;font-weight:700}}.route-amount{{color:#164c80;font-size:1.05rem}}.route-line{{font-weight:700;margin-top:9px}}.route-stations{{margin-top:5px;line-height:1.5}}.route-arrow{{color:#2474b7;font-weight:800;padding:0 6px}}.route-empty{{color:#697586;margin:5px 0}}.empty{{background:#fff;border-radius:12px;padding:24px}}
      @media(max-width:480px){{.approval-card dl{{grid-template-columns:1fr;gap:4px}}.approval-card dd{{margin-bottom:9px}}}}
      </style></head><body><main class="page"><header class="header"><h1>承認待ち一覧</h1>
      <p class="sub">登録済み承認者は全員分の申請を確認できます。承認・却下は担当承認者本人のみ操作できます。</p></header>
      <section class="card"><form method="get" action="/apply/approvals"><div class="filters">{filters}</div>
      <div class="actions"><button class="btn primary" type="submit">検索</button>
      <a class="btn secondary" href="/apply/approvals">条件をリセット</a></div></form></section>
      <div class="approval-list">{''.join(cards) or '<p class="empty">条件に一致する申請はありません。</p>'}</div>
      <nav>{nav}</nav><div class="actions"><a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></main>
      <script>(function(){{
        const kind=document.querySelector('select[name="kind"]');
        const leave=document.querySelector('select[name="leave_type"]');
        const box=document.getElementById('leave-type-field');
        function update(){{const show=kind.value==='leave';box.hidden=!show;box.style.display=show?'':'none';leave.disabled=!show;if(!show)leave.value='all';}}
        kind.addEventListener('change',update);update();
      }})();</script></body></html>'''
    return HTMLResponse(html, headers={'Cache-Control':'no-store'})

@router.post('/apply/approvals/{kind}/{request_id}/decision')
def decide(request: Request, request_id: int, kind: str, csrf_token: str = Form(...),
           decision: str = Form(...), comment: str = Form('')):
    user = get_user(request)
    if not user:
        raise HTTPException(401, 'ログインが必要です')
    expected = request.session.get('approval_csrf')
    if not isinstance(expected, str) or not secrets.compare_digest(expected, csrf_token):
        raise HTTPException(403, '確認トークンが無効です。一覧を開き直してください')
    if kind not in ('leave','address','name','commute'):
        raise HTTPException(422, '申請種類が不正です')
    if decision not in ('APPROVED','REJECTED'):
        raise HTTPException(422, '承認または却下を選択してください')
    if len(comment) > 2000:
        raise HTTPException(422, 'コメントは2000文字以内で入力してください')
    table = {'leave':'leave_requests','address':'address_requests','name':'name_change_requests','commute':'commute_requests'}[kind]
    history = {'leave':'leave_request_history','address':'address_request_history','name':'name_change_request_history','commute':'commute_request_history'}[kind]
    try:
        with connect() as conn:
            # UPDATEのWHEREでも担当者とPENDINGを再検証。二重承認を防ぐ。
            row = conn.execute(f'''UPDATE {table}
                SET status=%s, decided_at=CURRENT_TIMESTAMP, withdrawn_at=NULL,
                    updated_at=CURRENT_TIMESTAMP, decision_comment=%s
                WHERE request_id=%s AND approver_user_id=%s AND status='PENDING'
                RETURNING request_id''', (decision,comment.strip(),request_id,user)).fetchone()
            if row is None:
                raise HTTPException(409, '担当者ではないか、すでに処理済みです')
            conn.execute(f'''INSERT INTO {history}
                (request_id,actor_user_id,action,old_status,new_status)
                VALUES (%s,%s,%s,'PENDING',%s)''', (request_id,user,decision,decision))
    except psycopg.Error as exc:
        log.exception('承認・却下DB更新エラー kind=%s request_id=%s',kind,request_id)
        raise HTTPException(503,'承認・却下のDB更新に失敗しました') from exc
    return RedirectResponse('/apply/approvals',status_code=303)
