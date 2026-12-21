"""BankcodeJP Search API v3 proxy; APIキーはサーバー環境変数で管理。"""
import os
import re
import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

router = APIRouter()
BASE = 'https://apis.bankcode-jp.com/v3/banks'


def extract_name(data: dict, kind: str) -> str:
    """銀行/支店取得APIのネスト型と直下型の両方を受け付ける。"""
    if not isinstance(data, dict):
        raise HTTPException(502, '銀行検索APIの応答が不正です')
    nested = data.get('branch' if kind == 'branch' else 'bank')
    item = nested if isinstance(nested, dict) else data
    name = item.get('name')
    if not isinstance(name, str) or not name.strip():
        raise HTTPException(502, '銀行名・支店名を取得できません')
    return name.strip()


async def lookup(url: str, kind: str):
    key = os.getenv('BANKCODEJP_API_KEY')
    if not key:
        raise HTTPException(503, 'BANKCODEJP_API_KEYが未設定です')
    try:
        async with httpx.AsyncClient(timeout=7.0, follow_redirects=False) as client:
            resp = await client.get(url, headers={'x-api-key': key, 'Accept': 'application/json'})
        if resp.status_code == 404:
            raise HTTPException(404, '該当する銀行・支店がありません')
        if resp.status_code in (401, 403):
            raise HTTPException(503, '銀行検索APIの認証設定を確認してください')
        if resp.status_code == 429:
            raise HTTPException(503, '銀行検索APIの利用上限に達しました')
        resp.raise_for_status()
        name = extract_name(resp.json(), kind)
        return JSONResponse({'name': name}, headers={'Cache-Control': 'private, max-age=3600'})
    except httpx.RequestError as exc:
        raise HTTPException(503, '銀行検索APIに接続できません') from exc
    except (ValueError, httpx.HTTPStatusError) as exc:
        raise HTTPException(502, '銀行検索APIの応答を取得できません') from exc


@router.get('/api/bank-lookup/banks/{bank_code}')
async def bank(request: Request, bank_code: str):
    if not request.session.get('user_id'):
        raise HTTPException(401, 'ログインが必要です')
    if not re.fullmatch(r'[0-9]{4}', bank_code):
        raise HTTPException(422, '金融機関コードは4桁です')
    return await lookup(f'{BASE}/{bank_code}', 'bank')


@router.get('/api/bank-lookup/banks/{bank_code}/branches/{branch_code}')
async def branch(request: Request, bank_code: str, branch_code: str):
    if not request.session.get('user_id'):
        raise HTTPException(401, 'ログインが必要です')
    if not re.fullmatch(r'[0-9]{4}', bank_code) or not re.fullmatch(r'[0-9]{3}', branch_code):
        raise HTTPException(422, 'コードの桁数が不正です')
    return await lookup(f'{BASE}/{bank_code}/branches/{branch_code}', 'branch')
