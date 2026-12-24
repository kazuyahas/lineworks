"""LINE WORKS 社内申請ワークフロー FastAPI エントリーポイント。"""
import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from app.routers import admin_menu, admin_users, approvers_api, oauth_login
from app.routers import apply_legacy_pages, application_list, application_approvals, leave_halfday_ui
from app.routers import leave_submit, leave_edit, leave_withdraw
from app.routers import address_submit, address_edit, address_withdraw
from app.routers import name_change_submit, name_edit, name_withdraw
from app.routers import commute_workflow, commute_new_ui
from app.routers import bank_submit, bank_edit, bank_withdraw, bank_lookup
from app.routers import late_early_workflow, holidaywork_workflow, hr_approved
from app.routers import overtime_workflow
from app.routers import approver_maintenance, apply_menu_admin, default_approvers, default_admin_page
from app.routers import hr_admin_access  # noqa: F401
from app.default_script_middleware import DefaultApproverScriptMiddleware
from app.services.auth import get_access_token_with_expiry, start_token_refresh


@asynccontextmanager
async def lifespan(app: FastAPI):
    credential = await asyncio.to_thread(get_access_token_with_expiry)
    app.state.bot_access_token = credential
    app.state.access_token = credential.value
    refresh_task = await start_token_refresh(app)
    app.state.token_refresh_task = refresh_task
    try:
        yield
    finally:
        refresh_task.cancel()
        try:
            await refresh_task
        except asyncio.CancelledError:
            pass


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ['SESSION_SECRET'],
    session_cookie='lw_session',
    max_age=3600,
    same_site='lax',
    https_only=True,
)
app.add_middleware(DefaultApproverScriptMiddleware)
app.mount('/static', StaticFiles(directory='app/static'), name='static')

# 1. 認証・管理・共通 API
for router in (admin_menu.router, admin_users.router, approvers_api.router,
               oauth_login.router, default_approvers.router):
    app.include_router(router)

# 2. 新しい申請画面を先に登録
for router in (default_admin_page.router, apply_menu_admin.router,
               holidaywork_workflow.router, overtime_workflow.router,
               leave_halfday_ui.router,
               commute_new_ui.router):
    app.include_router(router)

# 3. 承認者の追加・削除
app.include_router(approver_maintenance.router)

# 4. 旧URL互換の申請画面
app.include_router(apply_legacy_pages.router)

# 5. 申請・編集・取り下げ・承認
for router in (
    application_list.router, application_approvals.router,
    leave_submit.router, leave_edit.router, leave_withdraw.router,
    address_submit.router, address_edit.router, address_withdraw.router,
    name_change_submit.router, name_edit.router, name_withdraw.router,
    commute_workflow.router, bank_submit.router, bank_edit.router,
    bank_withdraw.router, bank_lookup.router,
    late_early_workflow.router, hr_approved.router,
):
    app.include_router(router)

@app.get('/health')
async def health_check():
    return {'status': 'ok'}
