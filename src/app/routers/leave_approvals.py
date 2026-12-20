"""承認者本人向け休暇申請一覧・承認/却下。既存ルーターを変更せず追加する。"""
import logging
import os
import secrets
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
STATUS_LABELS = {'PENDING': '承認待ち', 'APPROVED': '承認済み', 'REJECTED': '却下', 'WITHDRAWN': '取り下げ'}
LEAVE_LABELS = {'paid': '有給休暇', 'summer': '夏季休暇', 'special': '特別休暇', 'absence': '欠勤'}


def h(value):
    return escape(str(value if value is not None else ''), quote=True)


def get_user(request):
    user = request.session.get('user_id')
    return user if isinstance(user, str) and user else None


def connect():
    url = os.getenv('DATABASE_URL')
    if not url:
        raise HTTPException(503, 'DATABASE_URLが未設定です')
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=10)


@router.get('/apply/approvals', response_class=HTMLResponse)
def approval_list(request: Request,
                  status: str = Query('PENDING'),
                  page: int = Query(1, ge=1, le=100000)):
    user = get_user(request)
    if not user:
        return RedirectResponse('/auth/login', status_code=303)
    if status not in ('all', *STATUS_LABELS):
        raise HTTPException(422, '検索条件が不正です')
    token = request.session.get('approval_csrf')
    if not isinstance(token, str):
        token = secrets.token_urlsafe(32)
        request.session['approval_csrf'] = token
    where = 'approver_user_id = %s'
    params = [user]
    if status != 'all':
        where += ' AND status = %s'
        params.append(status)
    try:
        with connect() as conn:
            total = conn.execute('SELECT count(*) AS n FROM leave_requests WHERE ' + where, params).fetchone()['n']
            rows = conn.execute('''SELECT lr.request_id, lr.applicant_user_id, lr.approver_user_id,
                    lr.leave_type, lr.leave_date, lr.leave_days, lr.approval_deadline, lr.applied_at,
                    lr.reason, lr.status, lr.decision_comment, lr.decided_at,
                    wu.display_name AS applicant_name
                    FROM leave_requests lr
                    LEFT JOIN workflow_users wu ON wu.user_id = lr.applicant_user_id
                    WHERE ''' + where.replace('approver_user_id', 'lr.approver_user_id').replace('AND status', 'AND lr.status') + '''
                    ORDER BY lr.applied_at DESC, lr.request_id DESC LIMIT %s OFFSET %s''',
                    params + [PAGE_SIZE, (page - 1) * PAGE_SIZE]).fetchall()
    except psycopg.Error as exc:
        log.exception('承認待ち一覧DB取得エラー')
        raise HTTPException(503, '申請一覧を取得できませんでした') from exc

    options = {'PENDING': '承認待ち', 'all': 'すべて', 'APPROVED': '承認済み', 'REJECTED': '却下', 'WITHDRAWN': '取り下げ'}
    selects = ''.join(f'<option value="{h(key)}" {"selected" if key == status else ""}>{h(label)}</option>' for key, label in options.items())
    cards = []
    for r in rows:
        applied = r['applied_at']
        if applied and applied.tzinfo:
            applied = applied.astimezone(ZoneInfo('Asia/Tokyo'))
        applied_text = applied.strftime('%Y/%m/%d %H:%M') if applied else ''
        action = ''
        if r['status'] == 'PENDING':
            action = f'''<form method="post" action="/apply/approvals/{r['request_id']}/decision"
              onsubmit="return confirm('この内容で確定しますか？');">
              <input type="hidden" name="csrf_token" value="{h(token)}">
              <label>承認・却下コメント（任意）<textarea name="comment" maxlength="2000" rows="3"></textarea></label>
              <div class="actions"><button class="btn primary" type="submit" name="decision" value="APPROVED">承認</button>
              <button class="btn secondary" type="submit" name="decision" value="REJECTED">却下</button></div></form>'''
        else:
            action = f'<p class="note">処理結果：{h(STATUS_LABELS.get(r["status"], r["status"]))}　{h(r["decision_comment"])}</p>'
        cards.append(f'''<article class="approval-card"><div class="card-head">
          <strong>申請番号：{h(r['request_id'])}</strong><span class="badge">{h(STATUS_LABELS.get(r['status'], r['status']))}</span></div>
          <dl><dt>申請者</dt><dd>{h(r['applicant_name'] or '氏名未登録')}</dd>
          <dt>申請日時</dt><dd>{h(applied_text)}</dd>
          <dt>休暇種類</dt><dd>{h(LEAVE_LABELS.get(r['leave_type'], r['leave_type']))}</dd>
          <dt>休暇日</dt><dd>{h(r['leave_date'])}</dd>
          <dt>休暇日数</dt><dd>{h(r['leave_days'])}日</dd>
          <dt>承認期限</dt><dd>{h(r['approval_deadline'])}</dd>
          <dt>理由</dt><dd>{h(r['reason'])}</dd></dl>{action}</article>''')
    if not cards:
        cards.append('<p class="empty">条件に一致する申請はありません。</p>')
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    nav = f'<p>{total}件 / {page}ページ目（全{pages}ページ）</p>'
    if page > 1:
        nav += f'<a class="btn secondary" href="/apply/approvals?{h(urlencode({"status": status, "page": page-1}))}">前へ</a> '
    if page < pages:
        nav += f'<a class="btn secondary" href="/apply/approvals?{h(urlencode({"status": status, "page": page+1}))}">次へ</a>'
    html = f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>承認待ち一覧</title><link rel="stylesheet" href="/static/style.css">
    <style>.approval-list{{display:grid;gap:14px;margin-top:18px}}.approval-card{{background:#fff;border:1px solid #dbe5f1;border-radius:14px;padding:18px;overflow-wrap:anywhere}}
    .card-head{{display:flex;justify-content:space-between;flex-wrap:wrap;gap:10px}}.badge{{background:#e8f2ff;color:#174c83;border-radius:20px;padding:5px 12px}}
    .approval-card dl{{display:grid;grid-template-columns:110px minmax(0,1fr);gap:9px}}.approval-card dt{{color:#64748b}}.approval-card dd{{margin:0;overflow-wrap:anywhere}}
    .approval-card textarea{{display:block;width:100%;box-sizing:border-box;padding:10px;border:1px solid #aab9c9;border-radius:9px;margin:7px 0}}
    .approval-card label{{display:block;font-weight:700}}.empty{{background:#fff;border-radius:12px;padding:24px}}
    @media(max-width:480px){{.approval-card dl{{grid-template-columns:1fr;gap:4px}}.approval-card dd{{margin-bottom:9px}}}}
    </style></head><body><main class="page"><header class="header"><h1>承認待ち一覧</h1><p class="sub">自分が承認者に指定された申請だけを表示します。</p></header>
    <section class="card"><form method="get" action="/apply/approvals"><label>ステータス
    <select name="status">{selects}</select></label><button class="btn primary" type="submit">検索</button></form></section>
    <div class="approval-list">{''.join(cards)}</div><nav>{nav}</nav>
    <div class="actions"><a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></main></body></html>'''
    return HTMLResponse(html, headers={'Cache-Control': 'no-store'})


@router.post('/apply/approvals/{request_id}/decision')
def decide(request: Request, request_id: int,
           csrf_token: str = Form(...),
           decision: str = Form(...),
           comment: str = Form('')):
    user = get_user(request)
    if not user:
        raise HTTPException(401, 'ログインが必要です')
    expected = request.session.get('approval_csrf')
    if not isinstance(expected, str) or not secrets.compare_digest(expected, csrf_token):
        raise HTTPException(403, '確認トークンが無効です。一覧を開き直してください')
    if decision not in ('APPROVED', 'REJECTED'):
        raise HTTPException(422, '承認または却下を選択してください')
    if len(comment) > 2000:
        raise HTTPException(422, 'コメントは2000文字以内で入力してください')
    try:
        with connect() as conn:
            # 承認待ちの申請だけを、指定された承認者本人が更新できる。
            row = conn.execute('''UPDATE leave_requests
                    SET status = %s, decided_at = CURRENT_TIMESTAMP,
                        withdrawn_at = NULL, updated_at = CURRENT_TIMESTAMP,
                        decision_comment = %s
                    WHERE request_id = %s AND approver_user_id = %s AND status = 'PENDING'
                    RETURNING request_id''', (decision, comment.strip(), request_id, user)).fetchone()
            if row is None:
                raise HTTPException(409, '対象が存在しないか、すでに処理済みです')
            conn.execute('''INSERT INTO leave_request_history
                 (request_id, actor_user_id, action, old_status, new_status)
                 VALUES (%s, %s, %s, 'PENDING', %s)''', (request_id, user, decision, decision))
    except psycopg.Error as exc:
        log.exception('承認・却下DB更新エラー request_id=%s', request_id)
        raise HTTPException(503, '承認・却下のDB更新に失敗しました') from exc
    return RedirectResponse('/apply/approvals', status_code=303)
