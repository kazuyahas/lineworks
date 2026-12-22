"""給与・賞与振込口座届：新規申請。口座情報はFernetで暗号化して保存。"""
import os
import json
import re
import unicodedata
import secrets
from datetime import date
from calendar import monthrange
from html import escape
from datetime import datetime
from cryptography.fernet import Fernet
import psycopg
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse

router = APIRouter()
REASONS={'new':'新規登録','change':'口座変更','other':'その他'}
TARGETS={'salary':'給与','bonus':'賞与','both':'給与・賞与の両方'}

def h(v): return escape(str(v if v is not None else ''),quote=True)
# 口座名義: 全角/半角カナ、空白、金融機関で使われる一部記号のみ。
KANA_RE = re.compile(r"[ァ-ヶーｦ-ﾟ 　・･（）()「」『』-]+\Z")
def validate_kana(value):
    value=unicodedata.normalize('NFC',str(value).strip())
    if not value or len(value)>100 or not KANA_RE.fullmatch(value):
        raise HTTPException(422,'口座名義（カナ）はカタカナで入力してください')
    return value

def user(request):
    u=request.session.get('user_id')
    if not isinstance(u,str) or not u: raise HTTPException(401,'ログインが必要です')
    return u

def key():
    secret=os.getenv('BANK_FERNET_KEY')
    if not secret: raise HTTPException(503,'銀行口座暗号化キーが設定されていません')
    try:return Fernet(secret.encode('ascii'))
    except (ValueError,TypeError):raise HTTPException(503,'銀行口座暗号化キーの設定が不正です')

def db():
    url=os.getenv('DATABASE_URL')
    if not url:raise HTTPException(503,'DATABASE_URLが未設定です')
    return psycopg.connect(url,connect_timeout=10)

def token(request):
    if not request.session.get('bank_csrf'):
        request.session['bank_csrf']=secrets.token_urlsafe(32)
    return request.session['bank_csrf']

def html(title,body):
    return HTMLResponse(f'''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{h(title)}</title><link rel="stylesheet" href="/static/style.css"><style>
    .bank-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}}.bank-grid label,.bank-full{{display:block;font-weight:700;margin:10px 0}}.bank-grid input,.bank-grid select,.bank-full input,.bank-full select,.bank-full textarea{{display:block;box-sizing:border-box;width:100%;padding:11px;border:1px solid #aab9c9;border-radius:8px;margin-top:6px;font-size:1rem}}.note{{color:#536578}}@media(max-width:600px){{.bank-grid{{grid-template-columns:1fr}}}}</style></head><body><main class="page"><header class="header"><h1>{h(title)}</h1></header><section class="card">{body}</section><script src="/static/bank_lookup_ui.js?v=2" defer></script><script>
(function(){{const form=document.querySelector('form[action^="/apply/bank/"]');if(!form)return;
const field=form.querySelector('[name="account_holder_kana"]');if(!field)return;
const valid=v=>/^[ァ-ヶーｦ-ﾟ 　・･（）()「」『』-]+$/.test(v.trim());
function check(){{field.setCustomValidity(valid(field.value)?'':'口座名義（カナ）はカタカナで入力してください');}}
field.addEventListener('input',check);form.addEventListener('submit',check);
}})();</script></main></body></html>''',headers={'Cache-Control':'no-store','Pragma':'no-cache'})

@router.get('/apply/bank/new',response_class=HTMLResponse)
def bank_new(request:Request):
    user(request)
    with db() as conn:
        approvers=conn.execute('SELECT user_id,display_name FROM workflow_approvers ORDER BY display_name').fetchall()
    opts=''.join(f'<option value="{h(u)}">{h(n)}</option>' for u,n in approvers)
    if not opts: raise HTTPException(503,'承認者が登録されていません')
    now=date.today()
    y=now.year+(now.month+2)//12
    m=(now.month+2)%12+1
    deadline=date(y,m,min(now.day,monthrange(y,m)[1])).isoformat()
    today=now.isoformat()
    body=f'''<p class="note">口座情報は登録時に暗号化します。入力内容を確認して申請してください。</p>
    <form action="/apply/bank/submit" method="post" autocomplete="off">
    <input type="hidden" name="csrf" value="{h(token(request))}">
    <label class="bank-full">承認者<select name="approver_user_id" required><option value="">選択してください</option>{opts}</select></label>
    <div class="bank-grid"><label>承認期限<input type="date" name="approval_deadline" required value="{deadline}"></label><label>変更適用日<input type="date" name="effective_date" required value="{today}"></label></div>
    <label class="bank-full">変更理由<select name="change_reason" required><option value="new">新規登録</option><option value="change">口座変更</option><option value="other">その他</option></select></label>
    <label class="bank-full">振込対象<select name="transfer_target" required><option value="both">給与・賞与の両方</option><option value="salary">給与のみ</option><option value="bonus">賞与のみ</option></select></label>
    <h2>振込先口座</h2><p class="note"><a href="https://zengin.ajtw.net/" target="_blank" rel="noopener noreferrer">銀行名・支店名からコードを調べる（外部サイト）</a></p><div class="bank-grid">
    <label>金融機関コード（4桁）<input name="bank_code" required inputmode="numeric" pattern="[0-9]{{4}}" maxlength="4" autocomplete="off"></label>
    <label>金融機関名<input name="bank_name" required maxlength="100" autocomplete="off"></label>
    <label>支店コード（3桁）<input name="branch_code" required inputmode="numeric" pattern="[0-9]{{3}}" maxlength="3" autocomplete="off"></label>
    <label>支店名<input name="branch_name" required maxlength="100" autocomplete="off"></label>
    <label>預金種目<select name="account_type" required><option value="ordinary">普通</option><option value="current">当座</option></select></label>
    <label>口座番号（7桁）<input name="account_number" required inputmode="numeric" pattern="[0-9]{{7}}" maxlength="7" autocomplete="off"></label>
    </div><label class="bank-full">口座名義（カナ）<input name="account_holder_kana" required maxlength="100" autocomplete="off" placeholder="ヤマダ タロウ"></label>
    <p class="note">口座名義は金融機関の登録表記に合わせてください。</p>
    <div class="actions"><button class="btn primary" type="submit">申請する</button><a class="btn secondary" href="/apply">申請メニューへ戻る</a></div></form>'''
    return html('給与・賞与振込口座届',body)

@router.post('/apply/bank/submit')
async def bank_submit(request:Request):
    uid=user(request)
    form=await request.form()
    supplied=str(form.get('csrf',''))
    expected=request.session.get('bank_csrf')
    if not isinstance(expected,str) or not secrets.compare_digest(supplied,expected):
        raise HTTPException(403,'CSRF検証に失敗しました。画面を開き直してください')
    def field(name,limit=100):
        v=str(form.get(name,'')).strip()
        if not v or len(v)>limit:raise HTTPException(422,f'{name}の入力を確認してください')
        return v
    approver=field('approver_user_id',200)
    reason=field('change_reason',20)
    target=field('transfer_target',20)
    if reason not in REASONS or target not in TARGETS:raise HTTPException(422,'申請区分が不正です')
    try:
        deadline=date.fromisoformat(field('approval_deadline',10))
        effective=date.fromisoformat(field('effective_date',10))
    except ValueError:raise HTTPException(422,'日付が不正です')
    bank_code=field('bank_code',4);branch_code=field('branch_code',3)
    number=field('account_number',7)
    if not re.fullmatch(r'[0-9]{4}',bank_code) or not re.fullmatch(r'[0-9]{3}',branch_code) or not re.fullmatch(r'[0-9]{7}',number):
        raise HTTPException(422,'金融機関コード・支店コード・口座番号を確認してください')
    typ=field('account_type',20)
    if typ not in ('ordinary','current'):raise HTTPException(422,'預金種目が不正です')
    payload={'bank_name':field('bank_name'),'bank_code':bank_code,'branch_name':field('branch_name'),
             'branch_code':branch_code,'account_type':typ,'account_number':number,
             'account_holder_kana':validate_kana(field('account_holder_kana'))}
    cipher=key().encrypt(json.dumps(payload,ensure_ascii=False).encode('utf-8')).decode('ascii')
    with db() as conn:
        if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s',(approver,)).fetchone():
            raise HTTPException(422,'承認者が不正です')
        rid=conn.execute('''INSERT INTO bank_requests(applicant_user_id,approver_user_id,approval_deadline,effective_date,change_reason,transfer_target,account_payload_encrypted,account_last4)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s) RETURNING request_id''',
            (uid,approver,deadline,effective,reason,target,cipher,number[-4:])).fetchone()[0]
        conn.execute('INSERT INTO bank_request_history(request_id,actor_user_id,action,new_status) VALUES(%s,%s,%s,%s)',(rid,uid,'CREATE','PENDING'))
    return RedirectResponse(f'/apply/bank/complete?request_id={rid}',status_code=303)

@router.get('/apply/bank/complete',response_class=HTMLResponse)
def bank_complete(request:Request,request_id:int):
    uid=user(request)
    with db() as conn:
        found=conn.execute('SELECT 1 FROM bank_requests WHERE request_id=%s AND applicant_user_id=%s',(request_id,uid)).fetchone()
    if not found:raise HTTPException(404,'申請が見つかりません')
    return html('申請完了',f'<p>給与・賞与振込口座届を受け付けました。</p><p>申請番号：{request_id}</p><p class="note">口座番号などの機密情報はこの画面には表示しません。</p><a class="btn secondary" href="/apply">申請メニューへ戻る</a>')
