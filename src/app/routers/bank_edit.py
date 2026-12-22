"""給与・賞与振込口座届の編集。申請者本人のPENDINGのみ。"""
import json
import re
import secrets
from datetime import date
from html import escape
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import RedirectResponse
from . import bank_submit as common
from .self_approval_policy import validate_self_approver

router=APIRouter()

def owned(conn,request_id,uid,lock=False):
    row=conn.execute('''SELECT approver_user_id,approval_deadline,effective_date,change_reason,
      transfer_target,account_payload_encrypted,account_last4,status
      FROM bank_requests WHERE request_id=%s AND applicant_user_id=%s'''+(' FOR UPDATE' if lock else ''),
      (request_id,uid)).fetchone()
    if not row:raise HTTPException(404,'対象の申請が見つかりません')
    if row[-1]!='PENDING':raise HTTPException(409,'申請中のみ編集できます')
    return row

def decrypt(token):
    try:return json.loads(common.key().decrypt(token.encode('ascii')).decode('utf-8'))
    except (InvalidToken,ValueError,UnicodeError,TypeError,json.JSONDecodeError):
        raise HTTPException(503,'口座情報を復号できません。暗号化キーを確認してください')

def field(form,name,limit=100,required=True):
    v=str(form.get(name,'')).strip()
    if len(v)>limit or (required and not v):raise HTTPException(422,f'{name}を確認してください')
    return v

@router.get('/apply/bank/{request_id}/edit')
def edit_form(request:Request,request_id:int):
    uid=common.user(request)
    with common.db() as conn:
        row=owned(conn,request_id,uid)
        approvers=conn.execute('SELECT user_id,display_name FROM workflow_approvers ORDER BY display_name').fetchall()
    appr,deadline,effective,why,target,encrypted,last4,_=row
    data=decrypt(encrypted)
    opts=''.join(f'<option value="{common.h(u)}" {"selected" if u==appr else ""}>{common.h(n)}</option>' for u,n in approvers)
    def select(name,labels,value):
        return f'<select name="{name}" required>'+''.join(f'<option value="{k}" {"selected" if k==value else ""}>{common.h(v)}</option>' for k,v in labels.items())+'</select>'
    def input_(name,label,value='',extra=''):
        return f'<label>{label}<input name="{name}" value="{common.h(value)}" {extra}></label>'
    body=f'''<p class="note">口座番号は末尾4桁のみ表示します。変更しない場合は空欄にしてください。</p>
    <form action="/apply/bank/{request_id}/edit" method="post" autocomplete="off">
    <input type="hidden" name="csrf" value="{common.h(common.token(request))}">
    <label class="bank-full">承認者<select name="approver_user_id" required>{opts}</select></label>
    <div class="bank-grid">{input_('approval_deadline','承認期限',deadline,'type="date" required')}{input_('effective_date','変更適用日',effective,'type="date" required')}</div>
    <label class="bank-full">変更理由{select('change_reason',common.REASONS,why)}</label>
    <label class="bank-full">振込対象{select('transfer_target',common.TARGETS,target)}</label>
    <h2>口座情報</h2><p class="note"><a href="https://zengin.ajtw.net/" target="_blank" rel="noopener noreferrer">銀行名・支店名からコードを調べる（外部サイト）</a></p><div class="bank-grid">
    {input_('bank_code','金融機関コード（4桁）',data.get('bank_code',''),'required pattern="[0-9]{4}" maxlength="4"')}
    {input_('bank_name','金融機関名',data.get('bank_name',''),'required maxlength="100"')}
    {input_('branch_code','支店コード（3桁）',data.get('branch_code',''),'required pattern="[0-9]{3}" maxlength="3"')}
    {input_('branch_name','支店名',data.get('branch_name',''),'required maxlength="100"')}
    <label>預金種目{select('account_type',{'ordinary':'普通','current':'当座'},data.get('account_type'))}</label>
    <label>口座番号（現在：***{common.h(last4)}）<input name="account_number" value="" placeholder="変更時のみ7桁を入力" pattern="[0-9]{7}" maxlength="7" inputmode="numeric" autocomplete="off"></label>
    </div>{input_('account_holder_kana','口座名義（カナ）',data.get('account_holder_kana',''),'required maxlength="100"')}
    <div class="actions"><button class="btn primary" type="submit">更新する</button><a class="btn secondary" href="/apply/my?kind=bank">申請一覧に戻る</a></div></form>'''
    return common.html('給与・賞与振込口座届の編集',body)

@router.post('/apply/bank/{request_id}/edit')
async def edit_save(request:Request,request_id:int):
    uid=common.user(request)
    form=await request.form()
    csrf=str(form.get('csrf',''))
    expected=request.session.get('bank_csrf')
    if not isinstance(expected,str) or not secrets.compare_digest(expected,csrf):raise HTTPException(403,'CSRF検証に失敗しました')
    appr=field(form,'approver_user_id',200)
    why=field(form,'change_reason',20)
    target=field(form,'transfer_target',20)
    typ=field(form,'account_type',20)
    if why not in common.REASONS or target not in common.TARGETS or typ not in ('ordinary','current'):
        raise HTTPException(422,'申請区分が不正です')
    try:
        deadline=date.fromisoformat(field(form,'approval_deadline',10))
        effective=date.fromisoformat(field(form,'effective_date',10))
    except ValueError:raise HTTPException(422,'日付が不正です')
    bcode=field(form,'bank_code',4);brcode=field(form,'branch_code',3)
    number=field(form,'account_number',7,required=False)
    if not re.fullmatch('[0-9]{4}',bcode) or not re.fullmatch('[0-9]{3}',brcode) or (number and not re.fullmatch('[0-9]{7}',number)):
        raise HTTPException(422,'銀行コード・支店コード・口座番号を確認してください')
    with common.db() as conn:
        row=owned(conn,request_id,uid,lock=True)
        validate_self_approver(conn,uid,appr)
        if not conn.execute('SELECT 1 FROM workflow_approvers WHERE user_id=%s',(appr,)).fetchone():
            raise HTTPException(422,'承認者が不正です')
        data=decrypt(row[5])
        data.update({'bank_name':field(form,'bank_name'),'bank_code':bcode,
          'branch_name':field(form,'branch_name'),'branch_code':brcode,
          'account_type':typ,'account_holder_kana':field(form,'account_holder_kana')})
        if number:data['account_number']=number
        last4=str(data['account_number'])[-4:]
        encrypted=common.key().encrypt(json.dumps(data,ensure_ascii=False).encode('utf-8')).decode('ascii')
        conn.execute('''UPDATE bank_requests SET approver_user_id=%s,approval_deadline=%s,effective_date=%s,
          change_reason=%s,transfer_target=%s,account_payload_encrypted=%s,account_last4=%s,
          updated_at=now() WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' ''',
          (appr,deadline,effective,why,target,encrypted,last4,request_id,uid))
        conn.execute('''INSERT INTO bank_request_history(request_id,actor_user_id,action,old_status,new_status)
          VALUES(%s,%s,'EDIT','PENDING','PENDING')''',(request_id,uid))
    return RedirectResponse('/apply/my?kind=bank',status_code=303)
