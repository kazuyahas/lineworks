"""総務部専用: 承認済み申請一覧と詳細。"""
import os
import json
import html
from datetime import date, datetime
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, Request, HTTPException, Query
from fastapi.responses import HTMLResponse

router = APIRouter()
KINDS = {
    'leave': ('休暇申請', 'leave_requests'),
    'address': ('住所変更申請', 'address_requests'),
    'name': ('氏名変更申請', 'name_change_requests'),
    'commute': ('通勤定期代変更届', 'commute_requests'),
    'bank': ('給与・賞与振込口座届', 'bank_requests'),
    'holidaywork': ('休日出勤申請', 'holidaywork_requests'),
}
LABELS = {
    'request_id':'申請番号','applicant_user_id':'申請者','approver_user_id':'承認者',
    'applied_at':'申請日時','approval_deadline':'承認期限','decided_at':'承認日時',
    'status':'申請状態','decision_comment':'承認コメント','updated_at':'更新日時',
    'withdrawn_at':'取り下げ日時','change_date':'変更日','effective_date':'適用日',
    'change_reason':'変更理由','reason':'理由','old_name':'変更前氏名','new_name':'変更後氏名',
    'old_address':'旧住所','new_address':'新住所','address_type':'住所区分',
    'commute_change':'通勤経路変更','nearest_station':'最寄り駅',
    'segments':'交通経路・区間情報','total_amount':'合計金額','amount':'金額',
    'residence':'居住地','transfer_target':'振込対象','account_last4':'口座番号末尾4桁',
    'leave_type':'休暇種類','leave_date':'休暇日','start_date':'開始日','end_date':'終了日',
    'leave_days':'休暇日数','applicant_name':'申請者名','approver_name':'承認者名',
    'account_number':'口座番号','bank_code':'銀行コード','bank_name':'銀行名',
    'branch_code':'支店コード','branch_name':'支店名','account_type':'預金種目',
    'account_holder':'口座名義','account_holder_kana':'口座名義（カナ）',
    'leave_unit':'休暇単位','half_period':'半休区分','vehicle_type':'交通用具',
    'deposit_type':'預金種目','reason_other':'その他の理由','total_price':'合計金額',
    'bank_branch_code':'支店コード',
    'holiday_work_date':'休日出勤日','start_time':'開始時刻','end_time':'終了時刻',
    'break_minutes':'休憩時間（分）','substitute_holiday':'振替休日',
    'holiday_work_detail':'休日出勤時の業務内容','holiday_work_reason':'休日出勤の理由',
}
CHOICES = {
    'status': {'APPROVED':'承認済み','PENDING':'申請中','REJECTED':'却下','WITHDRAWN':'取り下げ'},
    'leave_type': {'paid':'有給休暇','summer':'夏季休暇','special':'特別休暇','absence':'欠勤'},
    'leave_unit': {'full':'終日','half':'半休'},
    'half_period': {'morning':'午前半休','afternoon':'午後半休'},
    'address_type': {'own':'持ち家','rent':'賃貸','parent':'親元','company_house':'社宅','company_contract':'会社契約'},
    'change_reason': {'move':'転居','transfer':'転勤・異動','office_move':'事務所移転',
                      'price_change':'料金改定','route_change':'経路変更','new':'新規登録',
                      'change':'口座変更','other':'その他'},
    'vehicle_type': {'bicycle':'自転車','bike':'バイク','car':'乗用車'},
    'account_type': {'ordinary':'普通','current':'当座','savings':'貯蓄','normal':'普通','checking':'当座'},
    'deposit_type': {'ordinary':'普通','current':'当座'},
    'transfer_target': {'salary':'給与','bonus':'賞与','both':'給与・賞与'},
    'commute_change': {True:'あり',False:'なし'},
}

def display_value(key, value):
    if isinstance(value, datetime): return value.strftime('%Y-%m-%d %H:%M')
    if isinstance(value, date): return value.strftime('%Y-%m-%d')
    mapping = CHOICES.get(key, {})
    if isinstance(value, (str, bool)) and value in mapping: return mapping[value]
    if isinstance(value, (list, dict)): return translate_nested(value)
    return value

def translate_nested(value):
    if isinstance(value, list): return [translate_nested(v) for v in value]
    if isinstance(value, dict): return {LABELS.get(k, k): display_value(k, v) for k, v in value.items()}
    return value

def esc(value):
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, indent=2, default=str)
    return html.escape('' if value is None else str(value), quote=True)

def auth(req):
    uid = str(req.session.get('user_id') or '')
    allowed = {x.strip() for x in os.getenv('HR_USER_IDS', '').split(',') if x.strip()}
    if not uid: raise HTTPException(401, 'ログインしてください')
    if uid not in allowed: raise HTTPException(403, '総務部の閲覧権限がありません')

def names(cur, ids):
    ids = list({str(x) for x in ids if x})
    if not ids: return {}
    cur.execute('SELECT user_id, display_name FROM workflow_users WHERE user_id = ANY(%s)', (ids,))
    result = {str(r['user_id']): r['display_name'] for r in cur.fetchall()}
    cur.execute('SELECT user_id, display_name FROM workflow_approvers WHERE user_id = ANY(%s)', (ids,))
    for r in cur.fetchall(): result.setdefault(str(r['user_id']), r['display_name'])
    return result

def bank_decrypt(record):
    encrypted = record.pop('account_payload_encrypted', None)
    if not encrypted: return
    key = os.getenv('BANK_FERNET_KEY')
    if not key:
        record['口座情報'] = '暗号化キー未設定'; return
    try:
        from cryptography.fernet import Fernet
        data = json.loads(Fernet(key.encode()).decrypt(encrypted.encode() if isinstance(encrypted, str) else encrypted))
        if isinstance(data, dict):
            for k, v in data.items(): record[k] = v
        else: record['口座情報'] = data
    except Exception:
        record['口座情報'] = '復号できませんでした。管理者に確認してください'

# 申請TOPへ戻るボタン（一覧・詳細で共通）
def top_button():
    return '<p class="nav-actions"><a class="top-link" href="/apply">申請TOPに戻る</a></p>'

def render(title, body):
    style = '''body{font-family:Meiryo,system-ui;background:#f4f6fa;color:#203047}
    main{max-width:1350px;margin:30px auto}section{background:white;border-radius:12px;padding:22px;margin:16px 0}
    table{width:100%;border-collapse:collapse}th,td{padding:12px;border-bottom:1px solid #dde4ef;text-align:left;vertical-align:top}
    th{background:#eaf1fa;white-space:nowrap}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;margin:0}
    select,button{padding:10px}button{background:#175cd3;color:white;border:0;border-radius:6px}a{color:#175cd3}
    .nav-actions{margin:24px 0}.top-link{display:block;padding:14px;background:#eaf1f9;color:#1d4b7b;
    border-radius:11px;text-align:center;text-decoration:none;font-weight:700}
    .top-link:hover,.top-link:focus-visible{background:#dce9f7}'''
    page = '<!doctype html><html lang="ja"><head><meta charset="utf-8"><title>'+esc(title)+'</title><style>'+style+'</style></head><body><main>'+body+'</main></body></html>'
    return HTMLResponse(page, headers={'Cache-Control':'no-store','Pragma':'no-cache','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'})

@router.get('/apply/hr/approved')
def index(request: Request, kind: str = 'leave', page_no: int = Query(1, ge=1)):
    auth(request)
    if kind not in KINDS: raise HTTPException(400, '申請種類が不正です')
    title, table = KINDS[kind]
    with psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(f'SELECT count(*) AS n FROM {table} WHERE status=%s', ('APPROVED',))
            count = cur.fetchone()['n']
            cur.execute(f'''SELECT request_id,applicant_user_id,approver_user_id,applied_at,decided_at
                FROM {table} WHERE status=%s ORDER BY decided_at DESC NULLS LAST,request_id DESC
                LIMIT 50 OFFSET %s''', ('APPROVED', (page_no-1)*50))
            rows = cur.fetchall()
            lookup = names(cur, [x for r in rows for x in (r['applicant_user_id'], r['approver_user_id'])])
    options = ''.join(f'<option value="{k}" {"selected" if k == kind else ""}>{esc(v[0])}</option>' for k, v in KINDS.items())
    body = '<h1>総務部　承認済み申請一覧</h1><section><form><label>申請種類　<select name="kind">'+options+'</select></label> <button>検索する</button></form></section>'
    body += f'<section><h2>{esc(title)}　{count}件</h2><table><tr><th>申請番号</th><th>申請者</th><th>承認者</th><th>申請日時</th><th>承認日時</th><th>詳細</th></tr>'
    for r in rows:
        applicant = lookup.get(str(r['applicant_user_id'])) or '氏名未登録'
        approver = lookup.get(str(r['approver_user_id'])) or '氏名未登録'
        body += (f'<tr><td>{esc(r["request_id"])}</td><td>{esc(applicant)}</td><td>{esc(approver)}</td>'
                 f'<td>{esc(display_value("applied_at",r["applied_at"]))}</td>'
                 f'<td>{esc(display_value("decided_at",r["decided_at"]))}</td>'
                 f'<td><a href="/apply/hr/approved/{kind}/{r["request_id"]}">全項目を確認</a></td></tr>')
    if not rows: body += '<tr><td colspan="6">該当データはありません</td></tr>'
    body += '</table>'
    if page_no > 1: body += f'<a href="?kind={kind}&page_no={page_no-1}">前へ</a>　'
    if page_no*50 < count: body += f'<a href="?kind={kind}&page_no={page_no+1}">次へ</a>'
    return render('承認済み申請一覧', body+'</section>'+top_button())

@router.get('/apply/hr/approved/{kind}/{request_id}')
def detail(request: Request, kind: str, request_id: int):
    auth(request)
    if kind not in KINDS: raise HTTPException(404)
    title, table = KINDS[kind]
    with psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(f'SELECT * FROM {table} WHERE request_id=%s AND status=%s', (request_id, 'APPROVED'))
            row = cur.fetchone()
            if not row: raise HTTPException(404, '承認済み申請がありません')
            record = dict(row)
            lookup = names(cur, [record.get('applicant_user_id'), record.get('approver_user_id')])
    if kind == 'bank': bank_decrypt(record)
    body = f'<h1>{esc(title)}　申請番号 {request_id}</h1><p><a href="/apply/hr/approved?kind={kind}">一覧へ戻る</a></p><section><table>'
    for key, value in record.items():
        if key == 'account_payload_encrypted': continue
        if key in ('applicant_user_id', 'approver_user_id'):
            value = lookup.get(str(value)) or '氏名未登録'
        body += f'<tr><th>{esc(LABELS.get(key, key.replace("_", " ")))}</th><td><pre>{esc(display_value(key, value))}</pre></td></tr>'
    return render('承認済み申請詳細', body+'</table></section>'+top_button())
