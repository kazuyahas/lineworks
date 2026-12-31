import requests
import os
import json

BASE_API_URL = "https://www.worksapis.com/v1.0"

# 固定メニュー登録
# 管理者用apiでtest.httpでpostすると固定メニューをbotに登録する
# 固定メニュー変更時に１回のみ実施
def register_persistent_menu(menu_data: dict, token: str):
    """既存メニューがある場合は取得・削除・再登録。失敗時は復元を試行。"""
    bot_no = os.environ["LINEWORKS_BOT_NO"]
    url = f"{BASE_API_URL}/bots/{bot_no}/persistentmenu"
    headers = {
        "Content-Type": "application/json;charset=UTF-8",
        "Authorization": f"Bearer {token}",
    }
    current = requests.get(url, headers=headers, timeout=10)
    if current.status_code == 200:
        previous = current.json()
        if previous == menu_data:
            return 200, "固定メニューは登録済みです（変更なし）"
        # API削除後の登録に失敗した場合は旧メニューの復元を試みる。
        removed = requests.delete(url, headers=headers, timeout=10)
        if removed.status_code not in (200, 204):
            return removed.status_code, removed.text
    elif current.status_code == 404:
        previous = None
    else:
        return current.status_code, current.text

    try:
        resp = requests.post(url, headers=headers, json=menu_data, timeout=10)
    except requests.RequestException:
        if previous is not None:
            try:
                requests.post(url, headers=headers, json=previous, timeout=10)
            except requests.RequestException:
                pass
        raise
    if resp.status_code not in (200, 201, 204) and previous is not None:
        try:
            restored = requests.post(url, headers=headers, json=previous, timeout=10)
            return resp.status_code, resp.text + f" / 旧メニュー復元HTTP {restored.status_code}"
        except requests.RequestException:
            return resp.status_code, resp.text + " / 旧メニュー復元失敗"
    return resp.status_code, resp.text


def start_work_persistent_menu(menu_data: dict, token: str):
    bot_no = os.environ["13352293"]
    url = f"{BASE_API_URL}/bots/{bot_no}/persistentmenu"

    headers = {
        "Content-Type": "application/json;charset=UTF-8",
        "Authorization": f"Bearer {token}"
    }

    resp = requests.post(
        url,
        headers=headers,
        data=json.dumps(menu_data),
        timeout=10,
    )
    return resp.status_code, resp.text

