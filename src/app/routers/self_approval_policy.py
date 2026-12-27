"""本人承認ポリシー: 管理者だけ自己承認を許可する。"""
from fastapi import HTTPException

TABLES = {
    'leave': 'leave_requests',
    'address': 'address_requests',
    'name': 'name_change_requests',
    'commute': 'commute_requests',
    'bank': 'bank_requests',
    'late_early': 'late_early_requests',
    'holidaywork': 'holidaywork_requests',
    'overtime': 'overtime_requests',
}

def is_admin(conn, user_id: str) -> bool:
    return conn.execute('SELECT 1 FROM workflow_admins WHERE user_id=%s', (user_id,)).fetchone() is not None

def validate_self_approver(conn, applicant_id: str, approver_id: str) -> None:
    if applicant_id == approver_id and not is_admin(conn, applicant_id):
        raise HTTPException(403, '本人を承認者に指定できるのは管理者のみです')

def validate_self_decision(conn, kind: str, request_id: int, actor_id: str) -> None:
    table = TABLES.get(kind)
    if table is None:
        raise HTTPException(422, '申請種類が不正です')
    row = conn.execute(f'SELECT applicant_user_id FROM {table} WHERE request_id=%s', (request_id,)).fetchone()
    if row is None:
        raise HTTPException(404, '申請が見つかりません')
    applicant = row[0] if not isinstance(row, dict) else row['applicant_user_id']
    if str(applicant) == actor_id and not is_admin(conn, actor_id):
        raise HTTPException(403, '本人承認は管理者のみ可能です')
