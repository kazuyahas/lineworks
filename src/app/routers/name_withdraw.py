"""氏名変更申請の取り下げ。"""
import os,secrets
from fastapi import APIRouter,Request,HTTPException,Form
from fastapi.responses import RedirectResponse
from app.core.database import connect
router=APIRouter()
@router.post('/apply/name-change/{request_id}/withdraw')
def withdraw(request:Request,request_id:int,csrf_token:str=Form(...)):
    user=request.session.get('user_id')
    if not user:raise HTTPException(401,'ログインが必要です')
    expected=request.session.get('withdraw_csrf')
    if not isinstance(expected,str) or not secrets.compare_digest(expected,csrf_token):raise HTTPException(403,'CSRFトークンが無効です')
    with connect(os.environ['DATABASE_URL']) as conn:
        row=conn.execute("""UPDATE name_change_requests SET status='WITHDRAWN',withdrawn_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP WHERE request_id=%s AND applicant_user_id=%s AND status='PENDING' RETURNING request_id""",(request_id,user)).fetchone()
        if not row:raise HTTPException(409,'取り下げできない申請です')
        conn.execute("""INSERT INTO name_change_request_history (request_id,actor_user_id,action,old_status,new_status) VALUES (%s,%s,'WITHDRAWN','PENDING','WITHDRAWN')""",(request_id,user))
    return RedirectResponse('/apply/my',status_code=303)
