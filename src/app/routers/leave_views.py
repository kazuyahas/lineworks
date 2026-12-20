"""本人の休暇申請一覧: ステータス・申請日・休暇種類フィルタ、取り下げフォーム付き。"""
import os
import secrets
from datetime import datetime, date, timedelta
from calendar import monthrange
from html import escape
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()
PAGE_SIZE = 20
STATUSES = {'PENDING': '申請中', 'APPROVED': '承認済み', 'REJECTED': '却下', 'WITHDRAWN': '取り下げ'}
LEAVE_TYPES = {'paid': '有給休暇', 'summer': '夏季休暇', 'special': '特別休暇', 'absence': '欠勤'}
PERIODS = {'3m': '直近3か月', '1y': '1年以内', 'all': '全期間'}


def h(value):
    return escape(str(value if value is not None else ''), quote=True)


def months_ago(day, count):
    year = day.year + (day.month - 1 - count) // 12
    month = (day.month - 1 - count) % 12 + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def select_field(name, label, options, current):
    choices = ''.join(f'<option value="{h(key)}" {"selected" if key == current else ""}>{h(title)}</option>' for key, title in options.items())
    return f'<label>{h(label)}<select name="{h(name)}">{choices}</select></label>'


@router.get('/apply/my', response_class=HTMLResponse)
def my_requests(request: Request,
                status: str = Query('all'),
                period: str = Query('3m'),
                leave_type: str = Query('all'),
                page: int = Query(1, ge=1, le=100000)):
    user_id = request.session.get('user_id')
    if not isinstance(user_id, str) or not user_id:
        return RedirectResponse('/auth/login', status_code=303)
    if status not in ('all', *STATUSES):
        raise HTTPException(422, 'ステータスが不正です')
    if period not in PERIODS or leave_type not in ('all', *LEAVE_TYPES):
        raise HTTPException(422, '検索条件が不正です')
    db_url = os.getenv('DATABASE_URL')
    if not db_url:
        raise HTTPException(503, 'DATABASE_URLが未設定です')
    csrf = request.session.get('withdraw_csrf')
    if not isinstance(csrf, str):
        csrf = secrets.token_urlsafe(32)
        request.session['withdraw_csrf'] = csrf

    # 期間は「申請日時(applied_at)」を基準とする。
    today = datetime.now(ZoneInfo('Asia/Tokyo')).date()
    since = months_ago(today, 3) if period == '3m' else months_ago(today, 12) if period == '1y' else None
    where = ['r.applicant_user_id = %s']
    params = [user_id]
    if status != 'all':
        where.append('r.status = %s')
        params.append(status)
    if leave_type != 'all':
        where.append('r.leave_type = %s')
        params.append(leave_type)
    if since is not None:
        where.append('r.applied_at >= %s')
        params.append(since)
    condition = ' AND '.join(where)
    try:
        with psycopg.connect(db_url, row_factory=dict_row, connect_timeout=10) as conn:
            total = conn.execute('SELECT COUNT(*) AS n FROM leave_requests r WHERE ' + condition, params).fetchone()['n']
            rows = conn.execute('''SELECT r.request_id, r.applied_at, r.leave_date,
                     r.leave_type, r.leave_days, r.approval_deadline, r.reason, r.status,
                     r.decision_comment, COALESCE(a.display_name, r.approver_user_id) AS approver_name
                     FROM leave_requests r
                     LEFT JOIN workflow_approvers a ON a.user_id = r.approver_user_id
                     WHERE ''' + condition + ''' ORDER BY r.applied_at DESC, r.request_id DESC
                     LIMIT %s OFFSET %s''', params + [PAGE_SIZE, (page - 1) * PAGE_SIZE]).fetchall()
    except psycopg.Error as exc:
        raise HTTPException(503, '申請一覧を取得できませんでした') from exc

    status_opts = {'all': 'すべて', **STATUSES}
    type_opts = {'all': 'すべて', **LEAVE_TYPES}
    filters = (select_field('status', 'ステータス', status_opts, status)
               + select_field('period', '期間（申請日時基準）', PERIODS, period)
               + select_field('leave_type', '休暇種類', type_opts, leave_type))
    cards = []
    for r in rows:
        applied = r['applied_at']
        if applied and applied.tzinfo:
            applied = applied.astimezone(ZoneInfo('Asia/Tokyo'))
        applied_text = applied.strftime('%Y/%m/%d %H:%M') if applied else ''
        withdraw = ''
        edit_button = ''
        if r['status'] == 'PENDING':
            edit_button = f'<a class="btn primary" href="/apply/leave/{r["request_id"]}/edit">編集する</a>'
            withdraw = f'''<form method="post" action="/apply/leave/{r['request_id']}/withdraw"
                  onsubmit="return confirm('この申請を取り下げますか？');">
                  <input type="hidden" name="csrf_token" value="{h(csrf)}">
                  <button type="submit" class="btn secondary">取り下げる</button></form>'''
        comment = f'<dt>承認者コメント</dt><dd>{h(r["decision_comment"])}</dd>' if r['decision_comment'] else ''
        cards.append(f'''<article class="request-card">
          <div class="request-head"><strong>申請番号：{h(r['request_id'])}</strong><span class="badge">{h(STATUSES.get(r['status'], r['status']))}</span></div>
          <dl><dt>申請日時</dt><dd>{h(applied_text)}</dd>
          <dt>休暇日</dt><dd>{h(r['leave_date'])}</dd>
          <dt>休暇種類</dt><dd>{h(LEAVE_TYPES.get(r['leave_type'], r['leave_type']))}</dd>
          <dt>休暇日数</dt><dd>{h(r['leave_days'])}日</dd>
          <dt>承認者</dt><dd>{h(r['approver_name'])}</dd>
          <dt>承認期限</dt><dd>{h(r['approval_deadline'])}</dd>
          <dt>理由</dt><dd>{h(r['reason'])}</dd>{comment}</dl><div class="actions">{edit_button}{withdraw}</div>
        </article>''')
    if not cards:
        cards.append('<p class="empty">条件に一致する申請はありません。</p>')
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    def page_url(n):
        return '/apply/my?' + urlencode({'status': status, 'period': period, 'leave_type': leave_type, 'page': n})
    pager = f'<p>検索結果：{total}件 / {page}ページ目（全{pages}ページ）</p>'
    if page > 1:
        pager += f'<a class="btn secondary" href="{h(page_url(page-1))}">前へ</a> '
    if page < pages:
        pager += f'<a class="btn secondary" href="{h(page_url(page+1))}">次へ</a>'
    html = f'''<!doctype html><html lang="ja"><head><meta charset="utf-8">
      <meta name="viewport" content="width=device-width,initial-scale=1"><title>自分の休暇申請一覧</title>
      <link rel="stylesheet" href="/static/style.css">
      <style>
      .filters{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;align-items:end}}
      .filters label{{font-weight:700;display:block}}
      .filters select{{display:block;width:100%;margin-top:7px;padding:11px;border:1px solid #aab9c9;border-radius:9px;background:#fff;color:#172b4d}}
      .filters button{{margin-top:10px}}.request-list{{display:grid;gap:14px;margin-top:18px}}
      .request-card{{padding:17px;background:#fff;border:1px solid #dbe5f1;border-radius:14px;overflow-wrap:anywhere}}
      .request-head{{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}}
      .badge{{background:#e8f2ff;color:#174c83;padding:5px 12px;border-radius:20px}}
      .request-card dl{{display:grid;grid-template-columns:110px minmax(0,1fr);gap:9px;margin:16px 0}}
      .request-card dt{{color:#64748b}}.request-card dd{{margin:0;overflow-wrap:anywhere}}
      .empty{{padding:25px;text-align:center;background:#fff;border-radius:12px}}
      @media(max-width:480px){{.request-card dl{{grid-template-columns:1fr;gap:4px}}.request-card dd{{margin-bottom:8px}}}}
      </style></head><body><main class="page"><header class="header"><h1>自分の休暇申請一覧</h1></header>
      <section class="card"><form action="/apply/my" method="get"><div class="filters">{filters}</div>
      <div class="actions"><button class="btn primary" type="submit">検索</button>
      <a class="btn secondary" href="/apply/my">条件をリセット</a></div></form></section>
      <div class="request-list">{''.join(cards)}</div><nav>{pager}</nav>
      <div class="actions"><a class="btn primary" href="/apply/leave">新しく休暇申請する</a>
      <a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></main></body></html>'''
    return HTMLResponse(html, headers={'Cache-Control': 'no-store'})
