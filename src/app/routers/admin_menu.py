import requests
from fastapi import APIRouter, HTTPException, Request

from app.services.auth import TokenUnavailableError, get_valid_access_token
from app.services.bot import register_persistent_menu
from app.services.bot import start_work_persistent_menu

router = APIRouter()

MENU_DATA = {
    "content": {
        "actions": [
            {
                "type": "uri",
                "label": "申請メニュー",
                "uri": "https://lineworks-1.onrender.com/apply/"
            },
            {
                "type": "uri",
                "label": "出退勤連絡",
                "uri": "https://lineworks-attendance.onrender.com/attendance/entry"
            },
            {
                "type": "uri",
                "label": "勤怠メニュー",
                "uri": "https://lineworks-attendance.onrender.com/"
            }
        ]
    }
}

# 固定メニュー登録用api
# 初回のみtest.httpのpostを実行すると登録可能
@router.post("/admin/register_menu")
async def register_menu(request: Request):
    try:
        token = get_valid_access_token(request.app)
    except TokenUnavailableError:
        raise HTTPException(503, 'LINE WORKSアクセストークンを利用できません') from None
    try:
        status, text = register_persistent_menu(MENU_DATA, token)
    except requests.RequestException:
        raise HTTPException(502, 'LINE WORKS APIへの通信に失敗しました') from None
    return {"status": status, "response": text}


@router.post("/admin/start_work_menu")
async def start_work_menu(request: Request):
    START_WORK_MENU_DATA = {
        "content": {
            "actions": [
                {
                    "type": "message",
                    "label": "勤務開始（在宅）",
                    "text ": "勤務開始　在宅"
                },
                {
                    "type": "message",
                    "label": "勤務開始（出社）",
                    "text ": "勤務開始　出社"
                },
                {
                    "type": "message",
                    "label": "勤務終了（在宅）",
                    "text ": "勤務終了　在宅"
                },
                {
                    "type": "message",
                    "label": "勤務終了（出社）",
                    "text ": "勤務終了　出社"
                }
            ]
        }
    }
    try:
        token = get_valid_access_token(request.app)
    except TokenUnavailableError:
        raise HTTPException(503, 'LINE WORKSアクセストークンを利用できません') from None
    try:
        status, text = start_work_persistent_menu(START_WORK_MENU_DATA, token)
    except requests.RequestException:
        raise HTTPException(502, 'LINE WORKS APIへの通信に失敗しました') from None
    return {"status": status, "response": text}