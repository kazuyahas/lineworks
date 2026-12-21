import os

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.routers import apply
from app.routers import admin_menu
from app.routers import admin_users
from app.routers import approvers_api
from app.routers import oauth_login
from app.routers import application_approvals
from app.routers import leave_edit
from app.routers import leave_submit
from app.routers import application_list
from app.routers import leave_withdraw
from app.routers import address_submit,address_edit, address_withdraw
from app.routers import name_change_submit,name_edit, name_withdraw
from app.routers import commute_workflow
from app.routers import bank_submit,bank_edit, bank_withdraw
from app.routers import bank_lookup
from app.routers import late_early_workflow
from app.routers import hr_approved
from app.services.auth import get_access_token


# =====================================
# FastAPI 初期化
# =====================================

app = FastAPI()


# =====================================
# セッション管理
# =====================================

app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ["SESSION_SECRET"],
    session_cookie="lw_session",
    max_age=3600,
    same_site="lax",
    https_only=True
)


# =====================================
# 静的ファイル
# =====================================

app.mount(
    "/static",
    StaticFiles(directory="app/static"),
    name="static"
)


# =====================================
# LINE WORKS Bot用アクセストークン
# =====================================

@app.on_event("startup")
async def startup_event():
    app.state.access_token = get_access_token()


# =====================================
# ルーター登録
# =====================================

app.include_router(apply.router)
app.include_router(admin_menu.router)
app.include_router(admin_users.router)
# 承認者一覧取得API
app.include_router(approvers_api.router)
app.include_router(oauth_login.router)
# 休暇申請
app.include_router(application_approvals.router)
app.include_router(leave_edit.router)
app.include_router(leave_submit.router)
app.include_router(application_list.router)
app.include_router(leave_withdraw.router)
# 住所変更申請
app.include_router(address_submit.router)
app.include_router(address_edit.router)
app.include_router(address_withdraw.router)
#氏名変更申請
app.include_router(name_change_submit.router)
app.include_router(name_edit.router)
app.include_router(name_withdraw.router)
#交通費変更申請
app.include_router(commute_workflow.router)
#口座変更申請
app.include_router(bank_submit.router)
app.include_router(bank_edit.router)
app.include_router(bank_withdraw.router)

#遅刻・早退申請
app.include_router(late_early_workflow.router)
#口座登録
app.include_router(bank_lookup.router)
#総務部用承認済み一覧詳細取得
app.include_router(hr_approved.router)

# =====================================
# Render スリープ防止用API
# =====================================

@app.get("/health")
async def health_check():
    return {"status": "ok"}