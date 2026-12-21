"""LINE WORKS 社内申請ワークフローの FastAPI エントリーポイント。"""
import os
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

# 管理・認証・共通 API
from app.routers import admin_menu, admin_users, approvers_api, oauth_login
# 申請メニューと統合一覧
from app.routers import apply, application_list, application_approvals
# 申請種類別の処理
from app.routers import leave_submit, leave_edit, leave_withdraw
from app.routers import address_submit, address_edit, address_withdraw
from app.routers import name_change_submit, name_edit, name_withdraw
from app.routers import commute_workflow
from app.routers import bank_submit, bank_edit, bank_withdraw, bank_lookup
from app.routers import late_early_workflow, holidaywork_workflow
# 総務部用参照画面
from app.routers import hr_approved
from app.services.auth import get_access_token

# 1. FastAPI 初期化
app = FastAPI()

# 2. LINE WORKS OAuth セッション
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ['SESSION_SECRET'],
    session_cookie='lw_session',
    max_age=3600,
    same_site='lax',
    https_only=True,
)

# 3. CSS / JavaScript
app.mount('/static', StaticFiles(directory='app/static'), name='static')

# 4. LINE WORKS Bot アクセストークン
@app.on_event('startup')
async def startup_event():
    app.state.access_token = get_access_token()

# 5. 管理・認証・共通 API
app.include_router(admin_menu.router)
app.include_router(admin_users.router)
app.include_router(approvers_api.router)
app.include_router(oauth_login.router)

# 6. 休日出勤申請
# 重要: apply.py に旧 /apply/holidaywork が残っていても
# 新しい holidaywork_workflow の画面を優先するため、先に登録する。
app.include_router(holidaywork_workflow.router)

# 7. 申請 TOP・自分の申請一覧・統合承認一覧
app.include_router(apply.router)
app.include_router(application_list.router)
app.include_router(application_approvals.router)

# 8. 休暇申請
app.include_router(leave_submit.router)
app.include_router(leave_edit.router)
app.include_router(leave_withdraw.router)

# 9. 住所変更申請
app.include_router(address_submit.router)
app.include_router(address_edit.router)
app.include_router(address_withdraw.router)

# 10. 氏名変更申請
app.include_router(name_change_submit.router)
app.include_router(name_edit.router)
app.include_router(name_withdraw.router)

# 11. 通勤定期代変更届
app.include_router(commute_workflow.router)

# 12. 給与・賞与振込口座届 / 銀行・支店検索
app.include_router(bank_submit.router)
app.include_router(bank_edit.router)
app.include_router(bank_withdraw.router)
app.include_router(bank_lookup.router)

# 13. 遅刻・早退届
app.include_router(late_early_workflow.router)

# 14. 総務部専用の承認済み申請一覧・詳細
app.include_router(hr_approved.router)

# 15. Render ヘルスチェック
@app.get('/health')
async def health_check():
    return {'status': 'ok'}
