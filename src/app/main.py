import os

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.routers import apply
from app.routers import admin_menu
from app.routers import admin_users
from app.routers import approvers_api
from app.routers import oauth_login
from app.routers import leave_approvals
from app.routers import leave_edit
from app.routers import leave_submit
from app.routers import leave_views
from app.routers import leave_withdraw
from app.routers import address_submit
from app.routers import address_edit, address_withdraw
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
# 休暇申請_承認画面
app.include_router(leave_approvals.router)
# 休暇申請_一覧画面（承認待ち編集機能）
app.include_router(leave_edit.router)
# 休暇申請登録・完了画面
app.include_router(leave_submit.router)
# 休暇申請_一覧表示
app.include_router(leave_views.router)
# 休暇申請_申請取り下げ
app.include_router(leave_withdraw.router)
# 住所変更申請_登録画面
app.include_router(address_submit.router)
# 住所変更申請_編集機能
app.include_router(address_edit.router)
app.include_router(address_withdraw.router)

# =====================================
# Render スリープ防止用API
# =====================================

@app.get("/health")
async def health_check():
    return {"status": "ok"}