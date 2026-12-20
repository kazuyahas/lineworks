"""総務部専用・承認済み申請の参照画面。"""
import os
import json
import html
import logging
from datetime import date, datetime
from decimal import Decimal
from fastapi import APIRouter, HTTPException, Request, Query
from fastapi.responses import HTMLResponse
import psycopg
from psycopg.rows import dict_row

router = APIRouter()
LOG = logging.getLogger(__name__)
KINDS = {
    'leave': ('休暇申請', 'leave_requests'),
    'address': ('住所変更申請', 'address_requests'),
    'name': ('氏名変更申請', 'name_change_requests'),
    'commute': ('通勤定期代変更届', 'commute_requests'),
    'bank': ('給与・賞与振込口座届', 'bank_requests'),
}
# DBテーブル名は固定のホワイトリストのみ。ユーザー入力をSQLに埋め込まない。
HIDDEN = {'account_payload_encrypted'}


def authorized(request: Request):
    uid = str(request.session.get('user_id') or '')
    allowed = {x.strip() for x in os.getenv('HR_USER_IDS', '').split(',') if x.strip()}
    if not uid:
        raise HTTPException(401, 'ログインしてください')
    if not allowed or uid not in allowed:
        raise HTTPException(403, '総務部の閲覧権限がありません')
    return uid


def plain(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat(sep=' ') if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, indent=2, default=str)
    return '' if value is None else str(value)


def bank_fields(row):
    cipher = row.pop('account_payload_encrypted', None)
    if not cipher:
        return
    key = os.getenv('BANK_FERNET_KEY')
    if not key:
        row['口座情報'] = '暗号化キーが未設定のため表示できません'
        return
    try:
        from cryptography.fernet import Fernet
        data = json.loads(Fernet(key.encode()).decrypt(cipher.encode() if isinstance(cipher, str) else cipher))
        if isinstance(data, dict):
            for k, v in data.items():
                row['口座情報.' + str(k)] = v
        else:
            row['口座情報'] = data
    except Exception:
        LOG.exception('銀行口座情報の復号に失敗')
        row['口座情報'] = '復号に失敗しました（管理者に確認してください）'


def page(title, body):
    return HTMLResponse('''<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>''' + html.escape(title) + '''</title><style>
body{font-family:system-ui,"Meiryo",sans-serif;background:#f3f6fa;color:#203047;margin:0}
main{max-width:1350px;margin:28px auto;padding:0 24px}
h1{font-size:25px}.panel{background:white;border-radius:12px;padding:22px;margin:18px 0;box-shadow:0 2px 10px #dce3ee}
select,button{padding:11px 16px;border-radius:7px;border:1px solid #aebbd0;font-size:15px}
button{background:#175cd3;color:white;border:0;cursor:pointer}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{border-bottom:1px solid #e4eaf2;padding:12px;text-align:left;vertical-align:top}
th{background:#eaf1fa;white-space:nowrap}tr:hover{background:#f6faff}
a{color:#1454b8}pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:0;font:inherit}
.note{color:#596a80;font-size:13px}.scroll{overflow-x:auto}.details{max-width:1000px}
</style></head><body><main>''' + body + '</main></body></html>', headers={'Cache-Control':'no-store, no-cache, must-revalidate', 'Pragma':'no-cache', 'X-Content-Type-Options':'nosniff', 'Referrer-Policy':'no-referrer'})


def esc(v):
    return html.escape(plain(v), quote=True)


@router.get('/apply/hr/approved', response_class=HTMLResponse)
def approved_list(request: Request, kind: str = Query('leave'), page_no: int = Query(1, ge=1)):
    authorized(request)
    if kind not in KINDS:
        raise HTTPException(400, '申請種類が不正です')
    label, table = KINDS[kind]
    limit = 50
    with psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(f'SELECT COUNT(*) AS n FROM {table} WHERE status = %s', ('APPROVED',))
            total = cur.fetchone()['n']
            cur.execute(f'''SELECT request_id, applicant_user_id, approver_user_id, applied_at, decided_at
                             FROM {table} WHERE status = %s
                             ORDER BY decided_at DESC NULLS LAST, request_id DESC LIMIT %s OFFSET %s''',
                        ('APPROVED', limit, (page_no-1)*limit))
            rows = cur.fetchall()
    opts = ''.join(f'<option value="{k}" {"selected" if k == kind else ""}>{esc(v[0])}</option>' for k,v in KINDS.items())
    body = '<h1>総務部　承認済み申請一覧</h1><section class="panel"><form method="get"><label>申請種類　<select name="kind">' + opts + '</select></label> <button>検索する</button></form></section>'
    body += f'<section class="panel"><h2>{esc(label)}　{total}件</h2><div class="scroll"><table><thead><tr><th>申請番号</th><th>申請者ID</th><th>承認者ID</th><th>申請日時</th><th>承認日時</th><th>詳細</th></tr></thead><tbody>'
    for r in rows:
        rid = r['request_id']
        body += '<tr>' + ''.join(f'<td>{esc(r.get(k))}</td>' for k in ('request_id','applicant_user_id','approver_user_id','applied_at','decided_at')) + f'<td><a href="/apply/hr/approved/{kind}/{rid}">全項目を確認</a></td></tr>'
    if not rows:
        body += '<tr><td colspan="6">該当する承認済み申請はありません。</td></tr>'
    body += '</tbody></table></div>'
    if page_no > 1:
        body += f'<a href="?kind={kind}&page_no={page_no-1}">前へ</a>　'
    if page_no*limit < total:
        body += f'<a href="?kind={kind}&page_no={page_no+1}">次へ</a>'
    body += '</section><p class="note">総務部専用・参照のみ。1ページ50件。</p>'
    return page('承認済み申請一覧', body)


@router.get('/apply/hr/approved/{kind}/{request_id}', response_class=HTMLResponse)
def approved_detail(request: Request, kind: str, request_id: int):
    authorized(request)
    if kind not in KINDS:
        raise HTTPException(404, '申請種類が不正です')
    label, table = KINDS[kind]
    with psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(f'SELECT * FROM {table} WHERE request_id = %s AND status = %s', (request_id, 'APPROVED'))
            record = cur.fetchone()
    if not record:
        raise HTTPException(404, '承認済み申請が見つかりません')
    record = dict(record)
    if kind == 'bank':
        bank_fields(record)
    for field in HIDDEN:
        record.pop(field, None)
    body = f'<h1>{esc(label)}　申請番号 {request_id}</h1><p><a href="/apply/hr/approved?kind={kind}">← 一覧へ戻る</a></p><section class="panel details"><table><tbody>'
    for k, v in record.items():
        body += f'<tr><th>{esc(k)}</th><td><pre>{esc(v)}</pre></td></tr>'
    body += '</tbody></table></section><p class="note">総務部専用・参照のみ。画面共有・印刷時は個人情報に注意してください。</p>'
    return page('承認済み申請詳細', body)
