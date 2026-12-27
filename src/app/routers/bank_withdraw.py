"""給与・賞与振込口座届の取り下げ。本人のPENDINGのみ。"""
import secrets
from fastapi import APIRouter, Request, Form, HTTPException
from fastapi.responses import RedirectResponse
from . import bank_submit as common
router=APIRouter()
@router.post('/apply/bank/{request_id}/withdraw')
def withdraw(request:Request,request_id:int,csrf:str=Form(...)):
    uid=common.user(request)
    expected=request.session.get('bank_csrf')
    if not isinstance(expected,str) or not secrets.compare_digest(expected,csrf):
        raise HTTPException(403,'CSRF検証に失敗しました')
    with common.db() as conn:
        row=conn.execute('''UPDATE bank_requests SET status='WITHDRAWN',withdrawn_at=now(),updated_at=now()
          WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' RETURNING request_id''',(request_id,uid)).fetchone()
        if not row:raise HTTPException(409,'申請中の本人の申請のみ取り下げできます')
        conn.execute('''INSERT INTO bank_request_history(request_id,actor_user_id,action,old_status,new_status)
          VALUES(%s,%s,'WITHDRAW','PENDING','WITHDRAWN')''',(request_id,uid))
    return RedirectResponse('/apply/my?kind=bank',status_code=303)
