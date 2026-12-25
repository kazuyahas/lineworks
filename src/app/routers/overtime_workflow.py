"""残業届の新規申請・完了画面。"""
import logging
import os
import re
import secrets
from datetime import date, time
from html import escape

import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.core.database import connect
from app.routers.self_approval_policy import validate_self_approver

router = APIRouter()
logger = logging.getLogger(__name__)
DATE_PATTERN = re.compile(r'\d{4}-\d{2}-\d{2}\Z')
TIME_PATTERN = re.compile(r'(?:[01]\d|2[0-3]):[0-5]\d\Z')


def h(value):
    return escape('' if value is None else str(value), quote=True)


def db():
    database_url = os.getenv('DATABASE_URL')
    if not database_url:
        raise HTTPException(503, 'DATABASE_URLが設定されていません')
    return connect(database_url, row_factory=dict_row, connect_timeout=10)


def user(request):
    user_id = request.session.get('user_id')
    return user_id if isinstance(user_id, str) and user_id else ''


def csrf_token(request):
    value = request.session.get('overtime_csrf')
    if not isinstance(value, str) or not value:
        value = secrets.token_urlsafe(32)
        request.session['overtime_csrf'] = value
    return value


def verify_csrf(request, supplied):
    expected = request.session.get('overtime_csrf')
    if (not isinstance(expected, str) or not isinstance(supplied, str)
            or not secrets.compare_digest(expected, supplied)):
        raise HTTPException(403, 'CSRF検証に失敗しました')


def form_value(form, name):
    value = form.get(name, '')
    return value.strip() if isinstance(value, str) else ''


def parse_date(value, label, optional=False):
    if not value and optional:
        return None
    if not DATE_PATTERN.fullmatch(value):
        raise HTTPException(422, f'{label}を確認してください')
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(422, f'{label}を確認してください') from exc


def parse_time(value, label, optional=False):
    if not value and optional:
        return None
    if not TIME_PATTERN.fullmatch(value):
        raise HTTPException(422, f'{label}を確認してください')
    try:
        return time.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(422, f'{label}を確認してください') from exc


def validated_values(form):
    approver_id = form_value(form, 'approver_user_id')
    if not approver_id or len(approver_id) > 255:
        raise HTTPException(422, '承認者を選択してください')

    approval_deadline = parse_date(
        form_value(form, 'approval_deadline'), '承認期限', optional=True
    )
    overtime_date = parse_date(form_value(form, 'overtime_date'), '残業日')
    start_time = parse_time(form_value(form, 'start_time'), '開始時刻')
    end_time = parse_time(
        form_value(form, 'end_time'), '終了時刻', optional=True
    )

    work_description = form_value(form, 'work_description')
    overtime_reason = form_value(form, 'overtime_reason')
    if not work_description or len(work_description) > 2000:
        raise HTTPException(422, '業務内容は1～2000文字で入力してください')
    if not overtime_reason or len(overtime_reason) > 2000:
        raise HTTPException(422, '残業理由は1～2000文字で入力してください')

    return (
        approver_id,
        approval_deadline,
        overtime_date,
        start_time,
        end_time,
        work_description,
        overtime_reason,
    )


def form_page(request):
    today = date.today().isoformat()
    html = f'''<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>残業届</title><link rel="stylesheet" href="/static/style.css"></head>
<body><main class="page"><header class="header">
<div class="eyebrow">OVERTIME REQUEST</div><h1>残業届</h1>
<p class="sub">必要事項を入力して承認者に申請してください。</p>
</header><section class="card"><form id="overtime-form" method="post"
action="/apply/overtime/submit">
<input type="hidden" name="csrf_token" value="{h(csrf_token(request))}">
<div class="field"><label for="overtime-approver">承認者</label>
<select id="overtime-approver" name="approver_user_id" required disabled>
<option value="">承認者を読み込み中...</option></select>
<p id="overtime-approver-message" class="note" role="status"
aria-live="polite">承認者一覧を取得しています。</p></div>
<div class="field"><label for="overtime-deadline">承認期限（任意）</label>
<input id="overtime-deadline" name="approval_deadline" type="date"></div>
<div class="field"><label for="overtime-date">残業日</label>
<input id="overtime-date" name="overtime_date" type="date"
value="{today}" required></div>
<div class="field"><label for="overtime-start">開始時刻</label>
<input id="overtime-start" name="start_time" type="time" required></div>
<div class="field"><label for="overtime-end">終了時刻（任意）</label>
<input id="overtime-end" name="end_time" type="time"></div>
<div class="field"><label for="overtime-description">時間外勤務の業務内容</label>
<textarea id="overtime-description" name="work_description" maxlength="2000"
rows="3" required data-trim-required></textarea></div>
<div class="field"><label for="overtime-reason">時間外勤務の理由</label>
<textarea id="overtime-reason" name="overtime_reason" maxlength="2000"
rows="4" required data-trim-required></textarea></div>
<div class="actions"><button id="overtime-submit" class="btn primary"
type="submit" disabled>申請する</button>
<a class="btn secondary" href="/apply">申請メニューへ戻る</a></div>
</form></section></main>
<script>
(() => {{
  const form = document.getElementById('overtime-form');
  const approver = document.getElementById('overtime-approver');
  const submit = document.getElementById('overtime-submit');
  const message = document.getElementById('overtime-approver-message');
  const timePattern = /^(?:[01]\\d|2[0-3]):[0-5]\\d$/;
  form.addEventListener('input', event => {{
    if (event.target.matches('[data-trim-required]')) {{
      event.target.setCustomValidity('');
    }}
  }});
  form.addEventListener('submit', event => {{
    form.querySelectorAll('[data-trim-required]').forEach(field => {{
      field.setCustomValidity(field.value.trim() ? '' : '空白以外を入力してください。');
    }});
    for (const name of ['start_time', 'end_time']) {{
      const field = form.elements.namedItem(name);
      if (field.value && !timePattern.test(field.value)) {{
        field.setCustomValidity('時刻はHH:MM形式で入力してください。');
      }}
    }}
    if (!form.reportValidity()) event.preventDefault();
  }});
  (async () => {{
    try {{
      const response = await fetch('/api/approvers', {{
        credentials: 'same-origin', cache: 'no-store'
      }});
      if (!response.ok) throw new Error('承認者一覧を取得できませんでした。');
      const people = await response.json();
      if (!Array.isArray(people)) throw new Error('承認者一覧を取得できませんでした。');
      approver.replaceChildren(new Option('承認者を選択してください', ''));
      for (const person of people) {{
        if (typeof person.user_id === 'string' &&
            typeof person.display_name === 'string') {{
          approver.add(new Option(person.display_name, person.user_id));
        }}
      }}
      if (approver.options.length < 2) {{
        throw new Error('利用可能な承認者がいません。');
      }}
      approver.disabled = false;
      submit.disabled = false;
      message.textContent = '';
    }} catch (error) {{
      message.textContent = error.message ||
        '承認者一覧を取得できませんでした。画面を開き直してください。';
      approver.replaceChildren(new Option('承認者を取得できません', ''));
    }}
  }})();
}})();
</script></body></html>'''
    return HTMLResponse(
        html,
        headers={'Cache-Control': 'no-store', 'Pragma': 'no-cache'},
    )


@router.get('/apply/overtime', response_class=HTMLResponse)
def new(request: Request):
    if not user(request):
        return RedirectResponse('/auth/login', status_code=303)
    return form_page(request)


@router.post('/apply/overtime/submit')
async def submit(request: Request):
    applicant_id = user(request)
    if not applicant_id:
        raise HTTPException(401, 'ログインが必要です')

    form = await request.form()
    verify_csrf(request, form.get('csrf_token'))
    values = validated_values(form)
    approver_id = values[0]

    try:
        with db() as conn:
            validate_self_approver(conn, applicant_id, approver_id)
            approver = conn.execute(
                '''SELECT user_id FROM workflow_approvers
                   WHERE user_id=%s AND is_active=TRUE''',
                (approver_id,),
            ).fetchone()
            if not approver:
                raise HTTPException(422, '有効な承認者を選択してください')

            row = conn.execute(
                '''INSERT INTO public.overtime_requests
                   (applicant_user_id, approver_user_id, approval_deadline,
                    overtime_date, start_time, end_time, work_description,
                    overtime_reason)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                   RETURNING request_id''',
                (applicant_id, *values),
            ).fetchone()
            request_id = row['request_id']
            conn.execute(
                '''INSERT INTO public.overtime_request_history
                   (request_id, actor_user_id, action, old_status, new_status)
                   VALUES (%s,%s,'APPLIED',NULL,'PENDING')''',
                (request_id, applicant_id),
            )
    except psycopg.Error as exc:
        logger.error(
            '残業届申請DB登録失敗: error_type=%s SQLSTATE=%s',
            type(exc).__name__,
            getattr(exc, 'sqlstate', None),
        )
        raise HTTPException(503, '残業届の登録に失敗しました') from exc

    return RedirectResponse(
        f'/apply/overtime/complete/{request_id}', status_code=303
    )


@router.get(
    '/apply/overtime/complete/{request_id}', response_class=HTMLResponse
)
def complete(request: Request, request_id: int):
    applicant_id = user(request)
    if not applicant_id:
        return RedirectResponse('/auth/login', status_code=303)

    try:
        with db() as conn:
            row = conn.execute(
                '''SELECT request_id FROM public.overtime_requests
                   WHERE request_id=%s AND applicant_user_id=%s''',
                (request_id, applicant_id),
            ).fetchone()
    except psycopg.Error as exc:
        logger.error(
            '残業届完了確認DB失敗: error_type=%s SQLSTATE=%s',
            type(exc).__name__,
            getattr(exc, 'sqlstate', None),
        )
        raise HTTPException(503, '申請結果を確認できません') from exc
    if not row:
        raise HTTPException(404, '申請が見つかりません')

    return HTMLResponse(
        f'''<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>残業届 申請完了</title>
<link rel="stylesheet" href="/static/style.css"></head><body>
<main class="page"><header class="header"><h1>残業届を受け付けました</h1>
</header><section class="card"><p>申請番号：{h(request_id)}</p>
<p>状態：申請中</p><div class="actions">
<a class="btn secondary" href="/apply">申請メニューへ戻る</a>
</div></section></main></body></html>''',
        headers={'Cache-Control': 'no-store', 'Pragma': 'no-cache'},
    )


@router.post('/apply/overtime/{request_id}/withdraw')
def withdraw(
    request: Request,
    request_id: int,
    csrf_token_value: str = Form(..., alias='csrf_token'),
):
    applicant_id = user(request)
    if not applicant_id:
        raise HTTPException(401, 'ログインが必要です')
    verify_csrf(request, csrf_token_value)

    try:
        with db() as conn:
            row = conn.execute(
                '''UPDATE public.overtime_requests
                   SET status='WITHDRAWN', withdrawn_at=CURRENT_TIMESTAMP,
                       updated_at=CURRENT_TIMESTAMP
                   WHERE request_id=%s AND applicant_user_id=%s
                     AND status='PENDING'
                   RETURNING request_id''',
                (request_id, applicant_id),
            ).fetchone()
            if not row:
                raise HTTPException(409, '取り下げ可能な申請がありません')
            conn.execute(
                '''INSERT INTO public.overtime_request_history
                   (request_id, actor_user_id, action, old_status, new_status)
                   VALUES (%s,%s,'WITHDRAW','PENDING','WITHDRAWN')''',
                (request_id, applicant_id),
            )
    except psycopg.Error as exc:
        logger.error(
            '残業届取り下げDB失敗: error_type=%s SQLSTATE=%s',
            type(exc).__name__,
            getattr(exc, 'sqlstate', None),
        )
        raise HTTPException(503, '残業届の取り下げに失敗しました') from exc

    return RedirectResponse('/apply/my?kind=overtime', status_code=303)
