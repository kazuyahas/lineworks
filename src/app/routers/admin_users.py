import os
import time
import secrets

import jwt
import requests

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse
from html import escape


router = APIRouter()


# =====================================
# 管理者認証
# =====================================

def check_admin(request: Request):

    # OAuthでログインしたユーザーID
    user_id = request.session.get("user_id")

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="ログインが必要です"
        )

    # Render環境変数から管理者IDを取得
    admin_ids = {
        value.strip()
        for value in os.getenv(
            "WORKFLOW_ADMIN_USER_IDS", ""
        ).split(",")
        if value.strip()
    }

    if user_id not in admin_ids:
        raise HTTPException(
            status_code=403,
            detail="管理者権限がありません"
        )

    return user_id


# =====================================
# Service Account用アクセストークン
# =====================================

def get_user_read_token():

    now = int(time.time())

    payload = {
        "iss": os.environ["LINEWORKS_CLIENT_ID"],
        "sub": os.environ[
            "LINEWORKS_SERVICE_ACCOUNT_EMAIL"
        ],
        "iat": now,
        "exp": now + 1800
    }

    private_key_path = os.getenv(
        "LINEWORKS_PRIVATE_KEY_PATH",
        "/etc/secrets/private_20261014164535.key"
    )

    with open(
            private_key_path,
            "r",
            encoding="utf-8"
    ) as f:
        private_key = f.read()

    assertion = jwt.encode(
        payload,
        private_key,
        algorithm="RS256"
    )

    url = (
        "https://auth.worksmobile.com"
        "/oauth2/v2.0/token"
    )

    data = {
        "grant_type":
            "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "client_id":
            os.environ["LINEWORKS_CLIENT_ID"],
        "client_secret":
            os.environ["LINEWORKS_CLIENT_SECRET"],
        "assertion":
            assertion,
        "scope":
            "user.read"
    }

    response = requests.post(
        url,
        data=data,
        timeout=30
    )

    response.raise_for_status()

    return response.json()["access_token"]


# =====================================
# LINE WORKS全ユーザー取得
# =====================================

def get_all_users():

    token = get_user_read_token()

    url = (
        "https://www.worksapis.com"
        "/v1.0/users"
    )

    headers = {
        "Authorization": f"Bearer {token}"
    }

    users = []
    cursor = None
    seen_cursors = set()

    while True:

        params = {
            "count": 100
        }

        if cursor:
            params["cursor"] = cursor

        response = requests.get(
            url,
            headers=headers,
            params=params,
            timeout=30
        )

        response.raise_for_status()

        data = response.json()

        users.extend(data.get("users", []))

        cursor = data.get(
            "responseMetaData", {}
        ).get("nextCursor")

        if not cursor:
            break

        if cursor in seen_cursors:
            raise RuntimeError(
                "ページ取得が繰り返されたため中断しました"
            )

        seen_cursors.add(cursor)

    return users


# =====================================
# 管理者用ユーザー一覧画面
# =====================================

@router.get(
    "/admin/users",
    response_class=HTMLResponse
)
def admin_users(request: Request):

    check_admin(request)

    try:
        users = get_all_users()

    except (
            requests.RequestException,
            KeyError,
            OSError,
            RuntimeError
    ):
        raise HTTPException(
            status_code=502,
            detail="LINE WORKSユーザー一覧を取得できません"
        )

    rows = []

    for user in users:

        name = user.get("userName") or {}

        full_name = (
                (name.get("lastName") or "")
                + " "
                + (name.get("firstName") or "")
        ).strip()

        user_id = escape(
            str(user.get("userId", ""))
        )

        full_name = escape(full_name)

        email = escape(
            str(user.get("email", ""))
        )

        if user.get("isDeleted"):
            status = "削除済み"
        elif user.get("isSuspended"):
            status = "停止中"
        elif user.get("isPending"):
            status = "登録待ち"
        elif user.get("isAwaiting"):
            status = "待機中"
        else:
            status = "使用中"

        rows.append(f"""
            <tr>
                <td>{full_name}</td>
                <td>{user_id}</td>
                <td>{email}</td>
                <td>{status}</td>
            </tr>
        """)

    table_rows = "\n".join(rows)

    return f"""
    <!DOCTYPE html>
    <html lang="ja">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport"
              content="width=device-width, initial-scale=1">

        <title>LINE WORKSユーザー一覧</title>

        <style>
            body {{
                font-family: sans-serif;
                background: #f3f6fb;
                margin: 0;
                padding: 16px;
            }}

            h2 {{
                color: #1d3557;
            }}

            .container {{
                max-width: 1100px;
                margin: auto;
            }}

            .table-wrapper {{
                overflow-x: auto;
                background: white;
                border-radius: 12px;
            }}

            table {{
                border-collapse: collapse;
                width: 100%;
                min-width: 700px;
            }}

            th, td {{
                padding: 12px;
                border-bottom: 1px solid #ddd;
                text-align: left;
                font-size: 14px;
            }}

            th {{
                background: #1769c2;
                color: white;
            }}

            tr:nth-child(even) {{
                background: #f8fafc;
            }}

            .count {{
                margin-bottom: 16px;
                font-weight: bold;
            }}
        </style>
    </head>

    <body>
        <div class="container">

            <h2>LINE WORKSユーザー一覧</h2>

            <div class="count">
                取得件数：{len(users)}件
            </div>

            <div class="table-wrapper">
                <table>
                    <thead>
                        <tr>
                            <th>氏名</th>
                            <th>userId</th>
                            <th>ログインID</th>
                            <th>状態</th>
                        </tr>
                    </thead>

                    <tbody>
                        {table_rows}
                    </tbody>
                </table>
            </div>

        </div>
    </body>
    </html>
    """