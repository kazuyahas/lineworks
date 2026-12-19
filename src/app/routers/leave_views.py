"""申請者本人の休暇申請一覧。既存の apply.py と leave_submit.py は変更しない。"""
import os
import secrets
from html import escape
from urllib.parse import urlencode

import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()
PAGE_SIZE = 20
LEAVE_TYPES = {
    'paid': '有給休暇',
    'summer': '夏季休暇',
    'special': '特別休暇',
    'absence': '欠勤',
}
STATUSES = {
    'PENDING': '承認待ち',
    'APPROVED': '承認済み',
    'REJECTED': '却下',
    'WITHDRAWN': '取り下げ',
}


def text(value):
    return escape(str(value if value is not None else ''), quote=True)


def page_shell(title, content):
    return f'''<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{text(title)}</title>
  <link rel="stylesheet" href="/static/style.css?v=leave-list-1">
  <style>
    .request-list {{ display:grid; gap:12px; margin-top:18px; }}
    .request-card {{ background:#fff; border:1px solid #dbe5f1; border-radius:14px;
                     padding:16px; box-shadow:0 3px 14px rgba(20,40,80,.04); }}
    .request-head {{ display:flex; align-items:center; justify-content:space-between;
                     gap:10px; flex-wrap:wrap; margin-bottom:12px; }}
    .request-number {{ font-weight:700; font-size:17px; }}
    .status {{ display:inline-block; padding:4px 10px; border-radius:20px;
               background:#e8f2ff; color:#174c83; font-weight:700; font-size:13px; }}
    .status.APPROVED {{ background:#e5f6ec; color:#146a38; }}
    .status.REJECTED {{ background:#fde9e9; color:#9e2828; }}
    .status.WITHDRAWN {{ background:#edf0f4; color:#4b5563; }}
    .request-data {{ display:grid; grid-template-columns:120px minmax(0,1fr); gap:7px 12px; }}
    .request-data dt {{ color:#64748b; }}
    .request-data dd {{ margin:0; overflow-wrap:anywhere; }}
    .empty {{ padding:28px 18px; text-align:center; background:white;
              border-radius:14px; border:1px solid #dbe5f1; }}
    .pager {{ display:flex; gap:10px; margin:20px 0; flex-wrap:wrap; }}
    .pager a {{ display:inline-block; padding:10px 16px; background:#eaf1f9;
                border-radius:10px; color:#1d4b7b; text-decoration:none; font-weight:700; }}
    @media(max-width:480px) {{ .request-data {{ grid-template-columns:1fr; gap:2px; }}
       .request-data dd {{ margin-bottom:9px; font-weight:600; }} }}
  </style>
</head>
<body><main class="page">
  <header class="header"><div class="eyebrow">MY REQUESTS</div>
    <h1>{text(title)}</h1><p class="sub">ログイン中の本人の申請だけを表示します。</p>
  </header>
  {content}
  <div class="actions">
    <a class="btn primary" href="/apply/leave">新しく休暇申請する</a>
    <a class="btn secondary" href="/apply">申請メニューに戻る</a>
  </div>
</main></body></html>'''


@router.get('/apply/my', response_class=HTMLResponse)
def my_leave_requests(request: Request, page: int = Query(default=1, ge=1, le=100000)):
    user_id = request.session.get('user_id')
    if not isinstance(user_id, str) or not user_id:
        return RedirectResponse('/auth/login', status_code=303)

    database_url = os.getenv('DATABASE_URL')
    if not database_url:
        raise HTTPException(status_code=503, detail='DATABASE_URLが未設定です')

    csrf = request.session.get('withdraw_csrf')
    if not isinstance(csrf, str):
        csrf = secrets.token_urlsafe(32)
        request.session['withdraw_csrf'] = csrf

    offset = (page - 1) * PAGE_SIZE
    try:
        with psycopg.connect(database_url, row_factory=dict_row, connect_timeout=10) as conn:
            # ユーザーIDは画面から受け取らず、OAuthセッションだけを利用する。
            total = conn.execute(
                'SELECT COUNT(*) AS count FROM leave_requests WHERE applicant_user_id = %s',
                (user_id,),
            ).fetchone()['count']
            rows = conn.execute(
                '''SELECT r.request_id, r.applied_at, r.leave_date, r.leave_type,
                          r.leave_days, r.approval_deadline, r.reason, r.status,
                          r.decision_comment, r.decided_at,
                          COALESCE(a.display_name, r.approver_user_id) AS approver_name
                   FROM leave_requests r
                   LEFT JOIN workflow_approvers a ON a.user_id = r.approver_user_id
                   WHERE r.applicant_user_id = %s
                   ORDER BY r.applied_at DESC, r.request_id DESC
                   LIMIT %s OFFSET %s''',
                (user_id, PAGE_SIZE, offset),
            ).fetchall()
    except psycopg.Error as exc:
        raise HTTPException(status_code=503, detail='申請一覧を取得できません') from exc

    if not rows:
        if total == 0:
            content = '<div class="empty">まだ休暇申請はありません。</div>'
        else:
            content = '<div class="empty">このページに申請はありません。前のページに戻ってください。</div>'
    else:
        cards = []
        for row in rows:
            status = row['status']
            label = STATUSES.get(status, status)
            applied = row['applied_at'].strftime('%Y/%m/%d %H:%M') if row['applied_at'] else ''
            decision = ''
            if row['decision_comment']:
                decision = f'<dt>承認者コメント</dt><dd>{text(row["decision_comment"])}</dd>'
            withdraw = (f'''<form method="post" action="/apply/leave/{row['request_id']}/withdraw"
                onsubmit="return confirm('この申請を取り下げますか？');">
                <input type="hidden" name="csrf_token" value="{text(csrf)}">
                <button type="submit" class="btn secondary">取り下げる</button>
                </form>''' if status == 'PENDING' else '')
            cards.append(f'''<article class="request-card">
              <div class="request-head"><span class="request-number">申請番号：{row['request_id']}</span>
                <span class="status {text(status)}">{text(label)}</span></div>
              <dl class="request-data">
                <dt>申請日時</dt><dd>{text(applied)}</dd>
                <dt>休暇日</dt><dd>{text(row['leave_date'])}</dd>
                <dt>休暇種類</dt><dd>{text(LEAVE_TYPES.get(row['leave_type'], row['leave_type']))}</dd>
                <dt>休暇日数</dt><dd>{text(row['leave_days'])} 日</dd>
                <dt>承認者</dt><dd>{text(row['approver_name'])}</dd>
                <dt>承認期限</dt><dd>{text(row['approval_deadline'])}</dd>
                <dt>理由</dt><dd>{text(row['reason'])}</dd>
                {decision}
              </dl>
              {withdraw}
            </article>''')
        content = '<div class="request-list">' + '\n'.join(cards) + '</div>'

    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    pager = [f'<p class="note">全{total}件 / {page}ページ目（全{pages}ページ）</p>']
    if page > 1:
        pager.append(f'<a href="/apply/my?{urlencode({"page": page-1})}">前のページ</a>')
    if page < pages:
        pager.append(f'<a href="/apply/my?{urlencode({"page": page+1})}">次のページ</a>')
    content += '<nav class="pager" aria-label="ページ移動">' + ''.join(pager) + '</nav>'
    return HTMLResponse(page_shell('自分の休暇申請一覧', content), headers={'Cache-Control': 'no-store'})
