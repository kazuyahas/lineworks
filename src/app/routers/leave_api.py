from datetime import date
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from app.services.leave_db import connection
from app.services.leave_auth import current_user

router = APIRouter(prefix='/api/leave', tags=['leave'])

class LeaveApply(BaseModel):
    approver_id: str = Field(min_length=1, max_length=255)
    approval_deadline: date
    leave_type: Literal['paid', 'summer', 'special', 'absence']
    leave_date: date
    leave_days: Decimal = Field(gt=0, le=365, decimal_places=2)
    reason: str = Field(default='', max_length=2000)

class Decision(BaseModel):
    comment: str = Field(default='', max_length=2000)

COLUMNS = 'id,applicant_id,approver_id,approval_deadline,leave_type,leave_date,leave_days,reason,status,decision_comment,decided_at,created_at,updated_at'

def read_owned(conn, request_id, user):
    row = conn.execute(f'SELECT {COLUMNS} FROM leave_requests WHERE id=%s AND (applicant_id=%s OR approver_id=%s)',(request_id,user,user)).fetchone()
    if not row: raise HTTPException(404, '申請が見つかりません')
    return row

@router.post('/apply', status_code=201)
def create_leave(body: LeaveApply, user: str = Depends(current_user)):
    if body.approver_id == user: raise HTTPException(400, '自分自身は承認者にできません')
    if body.approval_deadline < date.today(): raise HTTPException(400, '承認期限は過去にできません')
    with connection() as conn:
        with conn.transaction():
            row = conn.execute(f'''INSERT INTO leave_requests
              (applicant_id,approver_id,approval_deadline,leave_type,leave_date,leave_days,reason)
              VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING {COLUMNS}''',
              (user,body.approver_id,body.approval_deadline,body.leave_type,body.leave_date,body.leave_days,body.reason)).fetchone()
            conn.execute('INSERT INTO leave_audit(request_id,actor_id,action) VALUES (%s,%s,%s)',(row['id'],user,'APPLY'))
            conn.execute('INSERT INTO leave_notifications(request_id,recipient_id,event_type) VALUES (%s,%s,%s)',(row['id'],body.approver_id,'APPLIED'))
    return row

@router.get('/my')
def my_leaves(user: str = Depends(current_user)):
    with connection() as conn:
        return conn.execute(f'SELECT {COLUMNS} FROM leave_requests WHERE applicant_id=%s ORDER BY created_at DESC LIMIT 100',(user,)).fetchall()

@router.get('/approvals')
def approvals(user: str = Depends(current_user)):
    with connection() as conn:
        return conn.execute(f"SELECT {COLUMNS} FROM leave_requests WHERE approver_id=%s AND status='PENDING' ORDER BY created_at LIMIT 100",(user,)).fetchall()

@router.get('/{request_id}')
def detail(request_id: int, user: str = Depends(current_user)):
    with connection() as conn: return read_owned(conn,request_id,user)

def transition(request_id: int, user: str, action: str, comment: str = ''):
    target = {'WITHDRAWN':'applicant_id','APPROVED':'approver_id','REJECTED':'approver_id'}[action]
    with connection() as conn:
        with conn.transaction():
            row = conn.execute(f'''UPDATE leave_requests SET status=%s,decision_comment=%s,
               decided_at=now(),updated_at=now()
               WHERE id=%s AND {target}=%s AND status='PENDING'
               RETURNING {COLUMNS}''',(action,comment,request_id,user)).fetchone()
            if not row: raise HTTPException(409,'権限がないか、すでに処理済みです')
            conn.execute('INSERT INTO leave_audit(request_id,actor_id,action,comment) VALUES (%s,%s,%s,%s)',(request_id,user,action,comment))
            recipient = row['approver_id'] if action=='WITHDRAWN' else row['applicant_id']
            conn.execute('INSERT INTO leave_notifications(request_id,recipient_id,event_type) VALUES (%s,%s,%s)',(request_id,recipient,action))
    return row

@router.post('/{request_id}/withdraw')
def withdraw(request_id: int,user: str=Depends(current_user)):
    return transition(request_id,user,'WITHDRAWN')

@router.post('/{request_id}/approve')
def approve(request_id: int,body: Decision,user: str=Depends(current_user)):
    return transition(request_id,user,'APPROVED',body.comment)

@router.post('/{request_id}/reject')
def reject(request_id: int,body: Decision,user: str=Depends(current_user)):
    if not body.comment.strip(): raise HTTPException(422,'却下理由を入力してください')
    return transition(request_id,user,'REJECTED',body.comment)
