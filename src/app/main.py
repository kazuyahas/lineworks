"""LINE WORKS 社内申請ワークフロー: FastAPI エントリーポイント。
同一URLの旧画面は登録時に除外し、新画面を一意にする。
"""
import os
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from app.routers import admin_menu, admin_users, approvers_api, oauth_login
from app.routers import apply, application_list, application_approvals, leave_halfday_ui
from app.routers import leave_submit, leave_edit, leave_withdraw
from app.routers import address_submit, address_edit, address_withdraw
from app.routers import name_change_submit, name_edit, name_withdraw
from app.routers import commute_workflow
from app.routers import bank_submit, bank_edit, bank_withdraw, bank_lookup
from app.routers import late_early_workflow, holidaywork_workflow, hr_approved
from app.routers import approver_maintenance, apply_menu_admin, default_approvers, default_admin_page
# hr_approved.auth を管理者テーブル判定に差し替える既存モジュール
from app.routers import hr_admin_access  # noqa: F401
from app.default_script_middleware import DefaultApproverScriptMiddleware
from app.services.auth import get_access_token

app = FastAPI()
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

@app.on_event('startup')
async def startup_event():
    app.state.access_token = get_access_token()

# 既存のルーターに含まれる旧GET画面だけを登録対象から外す。
# 元ファイルの編集・登録・削除などのPOST処理は残す。
EXCLUDED_GET_PATHS = (
    (apply.router, frozenset({'/apply', '/apply/leave', '/apply/holidaywork'})),
    (approver_maintenance.router, frozenset({'/apply/admin/approvers'})),
)

def include_without_old_pages(router):
    # APIRouter はハッシュ不可なので辞書キーにしない。参照同一性で判定する。
    excluded = next((paths for candidate, paths in EXCLUDED_GET_PATHS
                     if candidate is router), frozenset())
    if not excluded:
        app.include_router(router)
        return
    from fastapi import APIRouter
    clean = APIRouter()
    for route in router.routes:
        if (isinstance(route, APIRoute) and route.path in excluded
                and route.methods == {'GET'}):
            continue
        clean.routes.append(route)
    app.include_router(clean)

# 1. 認証・管理・共通API
for router in (admin_menu.router, admin_users.router, approvers_api.router,
               oauth_login.router, default_approvers.router):
    app.include_router(router)

# 2. 新画面を先に登録
for router in (default_admin_page.router, apply_menu_admin.router,
               holidaywork_workflow.router, leave_halfday_ui.router):
    app.include_router(router)

# 3. 承認者の追加・削除POSTは維持。旧管理画面GETだけ除外
include_without_old_pages(approver_maintenance.router)

# 4. 既存申請メニューの旧GET、新旧重複申請GETだけ除外
include_without_old_pages(apply.router)

# 5. 申請一覧・承認一覧・登録・編集・取り下げ・管理者一覧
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
