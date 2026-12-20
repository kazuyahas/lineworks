import os
import secrets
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
KIND = {'all':'すべて','leave':'休暇申請','address':'住所変更申請','name':'氏名変更申請'}
LEAVE = {'all':'すべて','paid':'有給休暇','summer':'夏季休暇','special':'特別休暇','absence':'欠勤'}
PERIOD = {'3m':'直近3か月','1y':'1年以内','all':'全期間'}
PAGE_SIZE = 20

def h(value):
    return escape(str(value if value is not None else ''), quote=True)

def months_ago(day, n):
    y = day.year + (day.month - 1 - n) // 12
    m = (day.month - 1 - n) % 12 + 1
    return date(y, m, min(day.day, monthrange(y, m)[1]))

def select_field(name, label, options, current, extra=''):
    choices = ''.join(f'<option value="{h(k)}" {"selected" if k == current else ""}>{h(v)}</option>' for k,v in options.items())
    return f'<label {extra}>{h(label)}<select name="{h(name)}">{choices}</select></label>'

def fetch(user, status, period, kind, leave_type, page):
    url = os.getenv('DATABASE_URL')
    if not url:
        raise HTTPException(503, 'DATABASE_URLが未設定です')
    since = None if period == 'all' else months_ago(datetime.now(ZoneInfo('Asia/Tokyo')).date(), 3 if period == '3m' else 12)
    queries, params = [], []
    for table, typ in (('leave_requests','leave'), ('address_requests','address'),('name_change_requests','name')):
        if kind not in ('all', typ):
            continue
        where = ['r.applicant_user_id = %s']
        args = [user]
        if status != 'all':
            where.append('r.status = %s'); args.append(status)
        if since:
            where.append('r.applied_at >= %s'); args.append(since)
        if typ == 'leave' and kind == 'leave' and leave_type != 'all':
            where.append('r.leave_type = %s'); args.append(leave_type)
        details = ('r.leave_date AS target_date, r.leave_type AS subtype, r.leave_days, r.reason AS details' if typ == 'leave' else
                   'r.change_date AS target_date, r.address_type AS subtype, NULL::numeric AS leave_days, r.new_address AS details' if typ == 'address' else
                   "r.change_date AS target_date, NULL::text AS subtype, NULL::numeric AS leave_days, CONCAT(r.old_name, ' → ', r.new_name, CASE WHEN COALESCE(r.reason,'') <> '' THEN ' / ' || r.reason ELSE '' END) AS details")
        queries.append(f'''SELECT '{typ}'::text AS kind, r.request_id, r.applied_at, r.approval_deadline,
            r.status, r.decision_comment, wa.display_name AS approver_name, {details}
            FROM {table} r LEFT JOIN workflow_approvers wa ON wa.user_id = r.approver_user_id
            WHERE {' AND '.join(where)}''')
        params.extend(args)
    union = ' UNION ALL '.join(queries)
    try:
        with psycopg.connect(url, row_factory=dict_row, connect_timeout=10) as conn:
            total = conn.execute('SELECT COUNT(*) AS n FROM (' + union + ') q', params).fetchone()['n']
            rows = conn.execute('SELECT * FROM (' + union + ') q ORDER BY applied_at DESC, kind, request_id DESC LIMIT %s OFFSET %s',
                                [*params, PAGE_SIZE, (page-1)*PAGE_SIZE]).fetchall()
        return rows, total
    except psycopg.Error as exc:
        raise HTTPException(503, '申請一覧を取得できませんでした') from exc

@router.get('/apply/my', response_class=HTMLResponse)
def my_requests(request: Request, status: str = Query('PENDING'), period: str = Query('3m'),
                kind: str = Query('all'), leave_type: str = Query('all'), page: int = Query(1, ge=1, le=100000)):
    user = request.session.get('user_id')
    if not isinstance(user, str) or not user:
        return RedirectResponse('/auth/login', status_code=303)
    if status not in ('all', *STATUS) or period not in PERIOD or kind not in KIND or leave_type not in LEAVE:
        raise HTTPException(422, '検索条件が不正です')
    # 休暇種類は休暇申請の検索時のみ有効。
    effective_leave_type = leave_type if kind == 'leave' else 'all'
    token = request.session.get('withdraw_csrf')
    if not isinstance(token, str):
        token = secrets.token_urlsafe(32)
        request.session['withdraw_csrf'] = token
    rows, total = fetch(user, status, period, kind, effective_leave_type, page)
    filters = (select_field('status','ステータス',{'all':'すべて', **STATUS},status) +
               select_field('period','期間（申請日時基準）',PERIOD,period) +
               select_field('kind','申請種類',KIND,kind, 'id="kind-field"') +
               select_field('leave_type','休暇種類',LEAVE,effective_leave_type, 'id="leave-type-field"'))
    cards = []
    for r in rows:
        is_leave = r['kind'] == 'leave'
        applied = r['applied_at']
        if applied and applied.tzinfo:
            applied = applied.astimezone(ZoneInfo('Asia/Tokyo'))
        applied_text = applied.strftime('%Y/%m/%d %H:%M') if applied else ''
        if is_leave:
            details = (f'<dt>休暇日</dt><dd>{h(r["target_date"])}</dd>'
                       f'<dt>休暇種類</dt><dd>{h(LEAVE.get(r["subtype"], r["subtype"]))}</dd>'
                       f'<dt>休暇日数</dt><dd>{h(r["leave_days"])}日</dd>'
                       f'<dt>理由</dt><dd>{h(r["details"])}</dd>')
        elif r['kind'] == 'name':
            details = (f'<dt>氏名変更日</dt><dd>{h(r["target_date"])}</dd>'
                       f'<dt>変更内容・理由</dt><dd>{h(r["details"])}</dd>')
        else:
            labels = {'own':'持ち家','rent':'賃貸','parent':'親元','company_house':'社宅','company_contract':'会社契約'}
            details = (f'<dt>住所変更日</dt><dd>{h(r["target_date"])}</dd>'
                       f'<dt>住所形態</dt><dd>{h(labels.get(r["subtype"], r["subtype"]))}</dd>'
                       f'<dt>新住所</dt><dd>{h(r["details"])}</dd>')
        actions = ''
        if r['status'] == 'PENDING' and is_leave:
            actions = (f'<a class="btn primary" href="/apply/leave/{r["request_id"]}/edit">編集する</a>'
                       f'<form method="post" action="/apply/leave/{r["request_id"]}/withdraw" onsubmit="return confirm(\'この申請を取り下げますか？\');">'
                       f'<input type="hidden" name="csrf_token" value="{h(token)}">'
                       '<button type="submit" class="btn secondary">取り下げる</button></form>')
        elif r['status'] == 'PENDING' and r['kind'] == 'address':
            actions = (f'<a class="btn primary" href="/apply/address/{r["request_id"]}/edit">編集する</a>'
                       f'<form method="post" action="/apply/address/{r["request_id"]}/withdraw" onsubmit="return confirm(\'この申請を取り下げますか？\');">'
                       f'<input type="hidden" name="csrf_token" value="{h(token)}">'
                       '<button type="submit" class="btn secondary">取り下げる</button></form>')
        elif r['status'] == 'PENDING' and r['kind'] == 'name':
            actions = (f'<a class="btn primary" href="/apply/name-change/{r["request_id"]}/edit">編集する</a>'
                       f'<form method="post" action="/apply/name-change/{r["request_id"]}/withdraw" onsubmit="return confirm(\'この申請を取り下げますか？\');">'
                       f'<input type="hidden" name="csrf_token" value="{h(token)}">'
                       '<button type="submit" class="btn secondary">取り下げる</button></form>')
        comment = f'<dt>承認者コメント</dt><dd>{h(r["decision_comment"])}</dd>' if r['decision_comment'] else ''
        cards.append(f'''<article class="request-card">
          <div class="request-head"><strong>{h(KIND[r['kind']])}　申請番号：{h(r['request_id'])}</strong>
          <span class="badge">{h(STATUS.get(r['status'],r['status']))}</span></div>
          <dl><dt>申請日時</dt><dd>{h(applied_text)}</dd>{details}
          <dt>承認者</dt><dd>{h(r['approver_name'] or '氏名未登録')}</dd>
          <dt>承認期限</dt><dd>{h(r['approval_deadline'])}</dd>{comment}</dl>
          <div class="actions">{actions}</div></article>''')
    pages = max(1, (total + PAGE_SIZE - 1)//PAGE_SIZE)
    def page_url(n):
        return '/apply/my?' + urlencode({'status':status,'period':period,'kind':kind,'leave_type':effective_leave_type,'page':n})
    pager = f'<p>検索結果：{total}件 / {page}ページ目（全{pages}ページ）</p>'
    if page > 1:
        pager += f'<a class="btn secondary" href="{h(page_url(page-1))}">前へ</a> '
    if page < pages:
        pager += f'<a class="btn secondary" href="{h(page_url(page+1))}">次へ</a>'
    html = f'''<!doctype html><html lang="ja"><head><meta charset="utf-8">
      <meta name="viewport" content="width=device-width,initial-scale=1"><title>自分の申請一覧</title>
      <link rel="stylesheet" href="/static/style.css"><style>
      .filters{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;align-items:end}}
      .filters label{{font-weight:700;display:block}}
      .filters select{{display:block;width:100%;margin-top:7px;padding:11px;border:1px solid #aab9c9;border-radius:9px;background:#fff;color:#172b4d}}
      .request-list{{display:grid;gap:14px;margin-top:18px}}
      .request-card{{padding:17px;background:#fff;border:1px solid #dbe5f1;border-radius:14px;overflow-wrap:anywhere}}
      .request-head{{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}}
      .badge{{background:#e8f2ff;color:#174c83;padding:5px 12px;border-radius:20px}}
      .request-card dl{{display:grid;grid-template-columns:110px minmax(0,1fr);gap:9px;margin:16px 0}}
      .request-card dt{{color:#64748b}}.request-card dd{{margin:0;overflow-wrap:anywhere;white-space:pre-wrap}}
      .request-card .actions{{display:flex;gap:10px;flex-wrap:wrap;align-items:center}}
      .empty{{padding:25px;text-align:center;background:#fff;border-radius:12px}}
      @media(max-width:480px){{.request-card dl{{grid-template-columns:1fr;gap:4px}}.request-card dd{{margin-bottom:8px}}}}
      </style></head><body><main class="page"><header class="header"><h1>自分の申請一覧</h1></header>
      <section class="card"><form action="/apply/my" method="get"><div class="filters">{filters}</div>
      <div class="actions"><button class="btn primary" type="submit">検索</button>
      <a class="btn secondary" href="/apply/my">条件をリセット</a></div></form></section>
      <div class="request-list">{''.join(cards) or '<p class="empty">条件に一致する申請はありません。</p>'}</div><nav>{pager}</nav>
      <div class="actions"><a class="btn primary" href="/apply/leave">新しく休暇申請する</a>
      
      <a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></main>
      <script>
      (function(){{
        const kind = document.querySelector('select[name="kind"]');
        const leave = document.querySelector('select[name="leave_type"]');
        const box = document.getElementById('leave-type-field');
        function update(){{
          const show = kind.value === 'leave';
          box.hidden = !show;
          box.style.display = show ? '' : 'none';
          leave.disabled = !show;
          if (!show) leave.value = 'all';
        }}
        kind.addEventListener('change', update);
        update();
      }})();
      </script></body></html>'''
    return HTMLResponse(html, headers={'Cache-Control':'no-store'})
