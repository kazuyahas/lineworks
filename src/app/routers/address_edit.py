"""住所変更申請の本人編集。GET/POST /apply/address/{request_id}/edit、対象選択 /apply/address/edit。"""
import os
import secrets
from datetime import date
from html import escape
from urllib.parse import quote
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, HTTPException, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from app.core.database import connect
from app.routers.self_approval_policy import validate_self_approver

router = APIRouter()
ADDRESS_TYPES = {'own':'持ち家','rent':'賃貸','parent':'親元','company_house':'社宅','company_contract':'会社契約'}

def h(value):
    return escape(str(value if value is not None else ''), quote=True)

def db():
    url = os.getenv('DATABASE_URL')
    if not url:
        raise HTTPException(503, 'DATABASE_URLが未設定です')
    return connect(url, row_factory=dict_row, connect_timeout=10)

def current_user(request):
    value = request.session.get('user_id')
    return value if isinstance(value, str) and value else None

def login():
    return RedirectResponse('/auth/login', status_code=303)

def token_for(request):
    token = request.session.get('address_edit_csrf')
    if not isinstance(token, str):
        token = secrets.token_urlsafe(32)
        request.session['address_edit_csrf'] = token
    return token

def page(title, body):
    return HTMLResponse(f'''<!doctype html><html lang="ja"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>{h(title)}</title>
    <link rel="stylesheet" href="/static/style.css"><style>
    .edit-card{{max-width:760px;margin:20px auto;padding:20px;background:white;border:1px solid #dbe5f1;border-radius:14px}}
    .edit-card label{{display:block;margin:14px 0;font-weight:700}}
    .edit-card input,.edit-card select,.edit-card textarea{{display:block;width:100%;box-sizing:border-box;padding:11px;margin-top:6px;border:1px solid #aab9c9;border-radius:9px;font:inherit}}
    .edit-card textarea{{min-height:85px}}.edit-card .actions{{display:flex;flex-wrap:wrap;gap:12px;margin-top:18px}}
    </style></head><body><main class="page"><header class="header"><h1>{h(title)}</h1></header>
    <section class="edit-card">{body}</section></main></body></html>''', headers={'Cache-Control':'no-store'})

def get_request(conn, request_id, user):
    return conn.execute('''SELECT * FROM address_requests
        WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' ''', (request_id,user)).fetchone()

@router.get('/apply/address/edit', response_class=HTMLResponse)
def address_edit_list(request: Request):
    user = current_user(request)
    if not user:
        return login()
    try:
        with db() as conn:
            rows = conn.execute('''SELECT request_id, change_date, new_address, applied_at
                FROM address_requests WHERE applicant_user_id=%s AND status='PENDING'
                ORDER BY applied_at DESC, request_id DESC LIMIT 100''', (user,)).fetchall()
    except psycopg.Error as exc:
        raise HTTPException(503,'編集対象を取得できませんでした') from exc
    items = ''.join(f'<p>申請番号：{h(r["request_id"])}　変更日：{h(r["change_date"])}　{h(r["new_address"])} '
                    f'<a class="btn primary" href="/apply/address/{r["request_id"]}/edit">編集する</a></p>' for r in rows)
    return page('住所変更申請の編集', (items or '<p>編集可能な住所変更申請はありません。</p>')+
                '<div class="actions"><a class="btn secondary" href="/apply/my">申請一覧に戻る</a></div>')

@router.get('/apply/address/{request_id}/edit', response_class=HTMLResponse)
def edit_form(request: Request, request_id: int):
    user = current_user(request)
    if not user:
        return login()
    try:
        with db() as conn:
            row = get_request(conn,request_id,user)
            if row is None:
                raise HTTPException(404,'編集できる申請がありません')
            approvers = conn.execute('SELECT user_id, display_name FROM workflow_approvers ORDER BY display_name').fetchall()
    except psycopg.Error as exc:
        raise HTTPException(503,'申請内容を取得できませんでした') from exc
    def inp(label,name,value,typ='text',required=True):
        return f'<label>{h(label)}<input type="{typ}" name="{h(name)}" value="{h(value)}" {"required" if required else ""}></label>'
    opts = ''.join(f'<option value="{h(a["user_id"])}" {"selected" if a["user_id"]==row["approver_user_id"] else ""}>{h(a["display_name"])}</option>' for a in approvers)
    address_opts = ''.join(f'<option value="{h(k)}" {"selected" if k==row["address_type"] else ""}>{h(v)}</option>' for k,v in ADDRESS_TYPES.items())
    commute_opts = ''.join(f'<option value="{v}" {"selected" if row["commute_change"] is flag else ""}>{label}</option>' for v,flag,label in [('true',True,'あり'),('false',False,'なし')])
    body = f'''<p>申請番号：{h(request_id)}　申請中の内容のみ編集できます。</p>
    <form method="post" action="/apply/address/{request_id}/edit">
    <input type="hidden" name="csrf_token" value="{h(token_for(request))}">
    <label>承認者<select name="approver_id" required>{opts}</select></label>
    {inp('承認期限','approval_deadline',row['approval_deadline'],'date')}
    {inp('住所変更日','change_date',row['change_date'],'date')}
    <label>住所形態<select name="address_type" required>{address_opts}</select></label>
    <label>通勤経路変更<select name="commute_change" required>{commute_opts}</select></label>
    {inp('最寄り駅','nearest_station',row['nearest_station'] or '',required=False)}
    <label>旧住所<textarea name="old_address">{h(row['old_address'])}</textarea></label>
    <label>新住所<textarea name="new_address" required>{h(row['new_address'])}</textarea></label>
    <div class="actions"><button class="btn primary" type="submit">更新する</button>
    <a class="btn secondary" href="/apply/my">キャンセル</a></div></form>'''
    return page('住所変更申請の編集',body)

@router.post('/apply/address/{request_id}/edit')
def save_edit(request: Request, request_id: int,
              csrf_token: str=Form(...), approver_id: str=Form(...),
              approval_deadline: date=Form(...), change_date: date=Form(...),
              address_type: str=Form(...), commute_change: str=Form(...),
              nearest_station: str=Form(''), old_address: str=Form(''), new_address: str=Form(...)):
    user = current_user(request)
    if not user:
        raise HTTPException(401,'ログインが必要です')
    expected = request.session.get('address_edit_csrf')
    if not isinstance(expected,str) or not secrets.compare_digest(expected,csrf_token):
        raise HTTPException(403,'確認トークンが無効です。編集画面を開き直してください')
    if address_type not in ADDRESS_TYPES or commute_change not in ('true','false'):
        raise HTTPException(422,'選択項目が不正です')
    if not new_address.strip() or any(len(v)>2000 for v in (new_address,old_address,nearest_station)):
        raise HTTPException(422,'住所等の入力内容を確認してください')
    try:
        with db() as conn:
            validate_self_approver(conn, user, approver_id)
            approver = conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s', (approver_id,)).fetchone()
            if not approver:
                raise HTTPException(422,'承認者が見つかりません')
            result = conn.execute('''UPDATE address_requests SET
                approver_user_id=%s, approval_deadline=%s, change_date=%s,
                address_type=%s, commute_change=%s, nearest_station=%s,
                old_address=%s, new_address=%s, updated_at=CURRENT_TIMESTAMP
                WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING'
                RETURNING request_id''',
                (approver_id,approval_deadline,change_date,address_type,
                 commute_change=='true',nearest_station.strip(),old_address.strip(),new_address.strip(),
                 request_id,user)).fetchone()
            if not result:
                raise HTTPException(409,'申請が存在しないか、すでに処理済みです')
    except psycopg.Error as exc:
        raise HTTPException(503,'申請の更新に失敗しました') from exc
    return RedirectResponse('/apply/my',status_code=303)
