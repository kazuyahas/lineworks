"""LINE WORKS 社内申請ワークフロー FastAPI エントリーポイント。"""
import os
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from app.routers import admin_menu, admin_users, approvers_api, oauth_login
from app.routers import apply, application_list, application_approvals
from app.routers import leave_submit, leave_edit, leave_withdraw
from app.routers import address_submit, address_edit, address_withdraw
from app.routers import name_change_submit, name_edit, name_withdraw
from app.routers import commute_workflow
from app.routers import bank_submit, bank_edit, bank_withdraw, bank_lookup
from app.routers import late_early_workflow, holidaywork_workflow
from app.routers import hr_approved
from app.routers import approver_maintenance, apply_menu_admin
from app.services.auth import get_access_token

# 1. FastAPI / LINE WORKS OAuth セッション
app = FastAPI()
app.add_middleware(SessionMiddleware,secret_key=os.environ['SESSION_SECRET'],session_cookie='lw_session',max_age=3600,same_site='lax',https_only=True)
# 2. CSS / JavaScript
app.mount('/static',StaticFiles(directory='app/static'),name='static')
# 3. LINE WORKS Bot
@app.on_event('startup')
async def startup_event():
    app.state.access_token=get_access_token()
# 4. 管理・認証・共通API
app.include_router(admin_menu.router)
app.include_router(admin_users.router)
app.include_router(approvers_api.router)
app.include_router(oauth_login.router)
# 5. 管理者限定の承認者整備
app.include_router(approver_maintenance.router)
# 6. 申請メニュー（旧apply.pyの /apply より先に登録）
app.include_router(apply_menu_admin.router)
# 7. 休日出勤申請（旧apply.pyの /apply/holidaywork より先に登録）
app.include_router(holidaywork_workflow.router)
# 8. 申請TOP以外の申請フォーム・統合一覧
app.include_router(apply.router)
app.include_router(application_list.router)
app.include_router(application_approvals.router)
# 9. 休暇申請
app.include_router(leave_submit.router)
app.include_router(leave_edit.router)
app.include_router(leave_withdraw.router)
# 10. 住所変更申請
app.include_router(address_submit.router)
app.include_router(address_edit.router)
app.include_router(address_withdraw.router)
# 11. 氏名変更申請
app.include_router(name_change_submit.router)
app.include_router(name_edit.router)
app.include_router(name_withdraw.router)
# 12. 通勤定期代変更届
app.include_router(commute_workflow.router)
# 13. 給与・賞与振込口座届
app.include_router(bank_submit.router)
app.include_router(bank_edit.router)
app.include_router(bank_withdraw.router)
app.include_router(bank_lookup.router)
# 14. 遅刻・早退届
app.include_router(late_early_workflow.router)
# 15. 総務部専用の承認済み申請一覧
app.include_router(hr_approved.router)
# 16. Renderヘルスチェック
@app.get('/health')
async def health_check():
    return {'status':'ok'}
