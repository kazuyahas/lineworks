"""総務部承認済み申請の一覧・詳細を管理者テーブル権限に統一。"""
from app.routers import hr_approved
from app.routers.approver_maintenance import require_admin

def auth(request):
    """既存hr_approvedの両GETエンドポイントから呼ばれる共通権限判定。"""
    require_admin(request)

# 既存の表示・復号・検索処理は変更せず、権限関数だけ差し替える。
hr_approved.auth = auth
