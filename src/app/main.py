"""LINE WORKS 社内申請ワークフロー FastAPI エントリーポイント。"""
import os
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from app.routers import admin_menu,admin_users,approvers_api,oauth_login
from app.routers import apply,application_list,application_approvals,leave_halfday_ui
from app.routers import leave_submit,leave_edit,leave_withdraw
from app.routers import address_submit,address_edit,address_withdraw
from app.routers import name_change_submit,name_edit,name_withdraw
from app.routers import commute_workflow
from app.routers import bank_submit,bank_edit,bank_withdraw,bank_lookup
from app.routers import late_early_workflow,holidaywork_workflow,hr_approved
from app.routers import approver_maintenance,apply_menu_admin,default_approvers,default_admin_page
# 既存の承認済み申請一覧・詳細の権限をworkflow_adminsに統一
from app.routers import hr_admin_access
from app.default_script_middleware import DefaultApproverScriptMiddleware
from app.services.auth import get_access_token
app=FastAPI()
app.add_middleware(SessionMiddleware,secret_key=os.environ['SESSION_SECRET'],session_cookie='lw_session',max_age=3600,same_site='lax',https_only=True)
app.add_middleware(DefaultApproverScriptMiddleware)
app.mount('/static',StaticFiles(directory='app/static'),name='static')
@app.on_event('startup')
async def startup_event(): app.state.access_token=get_access_token()
# 管理・認証・共通API
for router in (admin_menu.router,admin_users.router,approvers_api.router,oauth_login.router,default_approvers.router):
    app.include_router(router)
# 申請メニューと承認者整備の新画面を既存の同一URLより先に登録
app.include_router(default_admin_page.router)
app.include_router(approver_maintenance.router)
app.include_router(apply_menu_admin.router)
app.include_router(holidaywork_workflow.router)
# 新規休暇申請の半休表示ルーターを旧 /apply/leave より先に登録
app.include_router(leave_halfday_ui.router)
# 既存申請機能
for router in (apply.router,application_list.router,application_approvals.router,
    leave_submit.router,leave_edit.router,leave_withdraw.router,
    address_submit.router,address_edit.router,address_withdraw.router,
    name_change_submit.router,name_edit.router,name_withdraw.router,
    commute_workflow.router,bank_submit.router,bank_edit.router,bank_withdraw.router,
    bank_lookup.router,late_early_workflow.router,hr_approved.router):
    app.include_router(router)
@app.get('/health')
async def health_check(): return {'status':'ok'}
