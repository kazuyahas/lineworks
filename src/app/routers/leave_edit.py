"""申請者本人のPENDING休暇申請を編集。簡易版（編集履歴なし）。"""
import os
import secrets
import re
from datetime import date
from decimal import Decimal
from html import escape
from urllib.parse import quote

import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()
LEAVE_TYPES = {'paid': '有給休暇', 'summer': '夏季休暇', 'special': '特別休暇', 'absence': '欠勤'}


def h(value):
    return escape(str(value if value is not None else ''), quote=True)


def current_user(request):
    user = request.session.get('user_id')
    return user if isinstance(user, str) and user else None


def db():
    url = os.getenv('DATABASE_URL')
    if not url:
        raise HTTPException(503, 'DATABASE_URLが未設定です')
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=10)


def page(title, body):
    return HTMLResponse(f'''<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{h(title)}</title>
<link rel="stylesheet" href="/static/style.css"><style>
.edit-form .field{{margin:14px 0}}.edit-form input:not([type=radio]),.edit-form select,.edit-form textarea{{width:100%;box-sizing:border-box;padding:10px}}
.edit-form label{{display:block;margin-bottom:5px}}.edit-form .choice{{display:inline-block;margin-right:14px}}
.edit-form .choice input{{width:auto}}.edit-form .actions{{margin-top:20px}}
</style></head><body><main class="page"><header class="header"><h1>{h(title)}</h1></header>
<section class="card">{body}</section></main></body></html>''', headers={'Cache-Control': 'no-store'})


@router.get('/apply/leave/edit', response_class=HTMLResponse)
def editable_list(request: Request):
    user = current_user(request)
    if not user:
        return RedirectResponse('/auth/login', status_code=303)
    with db() as conn:
        rows = conn.execute('''SELECT request_id, leave_date, leave_type, leave_days
            FROM leave_requests WHERE applicant_user_id=%s AND status='PENDING'
            ORDER BY applied_at DESC, request_id DESC LIMIT 100''', (user,)).fetchall()
    items = ''.join(f'''<p><a class="btn secondary" href="/apply/leave/{r['request_id']}/edit">
        申請No.{h(r['request_id'])}　{h(r['leave_date'])}　{h(LEAVE_TYPES.get(r['leave_type'], r['leave_type']))}　{h(r['leave_days'])}日を編集</a></p>''' for r in rows)
    return page('申請中の休暇を編集', (items or '<p>編集可能な申請はありません。</p>') +
                '<p><a href="/apply/my">自分の申請一覧へ戻る</a></p>')


@router.get('/apply/leave/{request_id}/edit', response_class=HTMLResponse)
def edit_form(request: Request, request_id: int):
    user = current_user(request)
    if not user:
        return RedirectResponse('/auth/login', status_code=303)
    with db() as conn:
        r = conn.execute('''SELECT request_id, approver_user_id, approval_deadline,
            leave_type, leave_date, leave_days, reason FROM leave_requests
            WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' ''',
            (request_id, user)).fetchone()
        approvers = conn.execute('''SELECT user_id, display_name FROM workflow_approvers
            WHERE user_id <> %s ORDER BY display_name''', (user,)).fetchall()
    if r is None:
        raise HTTPException(404, '申請がないか、編集できない状態です')
    token = secrets.token_urlsafe(32)
    request.session['leave_edit_csrf'] = token
    reason = r['reason'] or ''
    reason = reason.replace('\r\n', '\n')
    period = 'morning' if reason.startswith('午前半休\n') or reason == '午前半休' else ('afternoon' if reason.startswith('午後半休\n') or reason == '午後半休' else 'morning')
    half = Decimal(str(r['leave_days'])) == Decimal('0.5')
    # 編集フォームには本文だけを表示。旧データの先頭にある半休区分は除去する。
    reason = re.sub(r'^(?:午前半休|午後半休)(?:\n|$)', '', reason, count=1)
    options = ''.join(f'<option value="{h(a["user_id"])}" {"selected" if a["user_id"] == r["approver_user_id"] else ""}>{h(a["display_name"])}</option>' for a in approvers)
    types = ''.join(f'<label class="choice"><input type="radio" name="leave_type" value="{h(k)}" {"checked" if r["leave_type"] == k else ""} required>{h(v)}</label>' for k, v in LEAVE_TYPES.items())
    body = f'''<form class="edit-form" method="post" action="/apply/leave/{request_id}/edit" id="editForm">
    <input type="hidden" name="csrf_token" value="{h(token)}">
    <div class="field"><label>承認者</label><select name="approver_id" required>{options}</select></div>
    <div class="field"><label>承認期限</label><input type="date" name="approval_deadline" value="{h(r['approval_deadline'])}" required></div>
    <div class="field"><label>休暇種類</label>{types}</div>
    <div class="field"><label>休暇日</label><input type="date" name="leave_date" value="{h(r['leave_date'])}" required></div>
    <div class="field"><label>休暇単位</label>
      <label class="choice"><input type="radio" name="leave_unit" value="full" {'' if half else 'checked'}>終日</label>
      <label class="choice"><input type="radio" name="leave_unit" value="half" {'checked' if half else ''}>半休</label></div>
    <div class="field" id="halfPeriod"><label>半休区分</label>
      <label class="choice"><input type="radio" name="half_period" value="morning" {'checked' if period == 'morning' else ''}>午前半休</label>
      <label class="choice"><input type="radio" name="half_period" value="afternoon" {'checked' if period == 'afternoon' else ''}>午後半休</label></div>
    <div class="field" id="daysField"><label>休暇日数</label><input type="number" name="leave_days" value="{h('1' if half else r['leave_days'])}" min="0.5" max="365" step="0.5" required></div>
    <div class="field"><label>理由</label><textarea name="reason" rows="4" maxlength="1990">{h(reason)}</textarea></div>
    <div class="actions"><button class="btn primary" type="submit">更新する</button>
    <a class="btn secondary" href="/apply/my">キャンセル</a></div></form>
    <script>
    (function() {{
      const units = document.querySelectorAll('input[name="leave_unit"]');
      const half = document.getElementById('halfPeriod');
      const days = document.getElementById('daysField');
      function sync() {{ const isHalf = document.querySelector('input[name="leave_unit"]:checked').value === 'half';
        half.style.display = isHalf ? '' : 'none'; days.style.display = isHalf ? 'none' : ''; }}
      units.forEach(e => e.addEventListener('change', sync)); sync();
    }})();
    </script>'''
    return page('休暇申請の編集', body)


@router.post('/apply/leave/{request_id}/edit')
def save_edit(request: Request, request_id: int,
              csrf_token: str = Form(...), approver_id: str = Form(...),
              approval_deadline: date = Form(...), leave_type: str = Form(...),
              leave_date: date = Form(...), leave_unit: str = Form(...),
              half_period: str = Form('morning'), leave_days: Decimal = Form(...),
              reason: str = Form('')):
    user = current_user(request)
    if not user:
        raise HTTPException(401, 'ログインしてください')
    expected = request.session.get('leave_edit_csrf')
    if not isinstance(expected, str) or not secrets.compare_digest(expected, csrf_token):
        raise HTTPException(403, '確認トークンが無効です。編集画面を開き直してください')
    if leave_type not in LEAVE_TYPES or leave_unit not in ('full', 'half'):
        raise HTTPException(422, '休暇種類または休暇単位が不正です')
    if approver_id == user:
        raise HTTPException(422, '自分自身を承認者にはできません')
    # 入力値に旧半休区分が残っていても除去してから、新しい区分を確定する。
    reason = reason.replace('\r\n', '\n')
    reason = re.sub(r'^(?:午前半休|午後半休)(?:\n|$)', '', reason, count=1)
    if len(reason) > 1990:
        raise HTTPException(422, '理由が長すぎます')
    if leave_unit == 'half':
        if half_period not in ('morning', 'afternoon'):
            raise HTTPException(422, '半休区分が不正です')
        leave_days = Decimal('0.5')
        prefix = '午前半休' if half_period == 'morning' else '午後半休'
        reason = prefix + ('\n' + reason if reason else '')
    elif not (Decimal('0') < leave_days <= Decimal('365')) or leave_days % Decimal('0.5') != 0:
        raise HTTPException(422, '休暇日数は0.5～365の0.5日単位で指定してください')
    try:
        with db() as conn:
            # 承認者の存在確認と申請更新を同一トランザクションで実行
            approver = conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s', (approver_id,)).fetchone()
            if not approver:
                raise HTTPException(422, '承認者が登録されていません')
            row = conn.execute('''UPDATE leave_requests SET
                approver_user_id=%s, approval_deadline=%s, leave_type=%s,
                leave_date=%s, leave_days=%s, reason=%s, updated_at=CURRENT_TIMESTAMP
                WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING'
                RETURNING request_id''', (approver_id, approval_deadline, leave_type,
                    leave_date, leave_days, reason, request_id, user)).fetchone()
            if row is None:
                raise HTTPException(409, '申請が存在しないか、すでに処理されています')
    except psycopg.Error as exc:
        raise HTTPException(503, 'DB更新に失敗しました') from exc
    return RedirectResponse('/apply/my', status_code=303)
