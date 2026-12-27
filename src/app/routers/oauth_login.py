"""LINE WORKS User Account OIDC login. Existing Service Account auth.py remains unchanged."""
import os
import secrets
from urllib.parse import urlencode

import jwt
import requests
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

router = APIRouter(prefix='/auth', tags=['oauth'])
AUTH_URL = 'https://auth.worksmobile.com/oauth2/v2.0/authorize'
TOKEN_URL = 'https://auth.worksmobile.com/oauth2/v2.0/token'
CALLBACK_URL = 'https://lineworks-1.onrender.com/auth/callback'


def config():
    names = ['LINEWORKS_CLIENT_ID', 'LINEWORKS_CLIENT_SECRET', 'LINEWORKS_TENANT_ID']
    if any(not os.getenv(name) for name in names):
        raise HTTPException(503, 'LINE WORKS OAuthの環境変数が不足しています')
    return (os.environ[name] for name in names)


@router.get('/login')
def login(request: Request):
    client_id, _, _ = config()
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    request.session.clear()
    request.session['oauth_state'] = state
    request.session['oauth_nonce'] = nonce
    query = urlencode({
        'client_id': client_id,
        'redirect_uri': CALLBACK_URL,
        'scope': 'openid',
        'response_type': 'code',
        'state': state,
        'nonce': nonce,
    })
    return RedirectResponse(f'{AUTH_URL}?{query}', status_code=302)


@router.get('/callback')
def callback(request: Request, code: str | None = None,
             state: str | None = None, error: str | None = None):
    saved_state = request.session.pop('oauth_state', None)
    saved_nonce = request.session.pop('oauth_nonce', None)
    if error or not code or not state or not saved_state or not saved_nonce:
        raise HTTPException(400, 'ログインがキャンセルされたか認証状態が失われました')
    if not secrets.compare_digest(state, saved_state):
        raise HTTPException(400, '認証状態が一致しません')
    client_id, client_secret, tenant_id = config()
    try:
        resp = requests.post(TOKEN_URL, data={
            'grant_type': 'authorization_code',
            'code': code,
            'client_id': client_id,
            'client_secret': client_secret,
            'redirect_uri': CALLBACK_URL,
        }, timeout=10)
        resp.raise_for_status()
        id_token = resp.json()['id_token']
        discovery_url = f'https://auth.worksmobile.com/{tenant_id}/.well-known/openid-configuration'
        discovery_resp = requests.get(discovery_url, timeout=10)
        discovery_resp.raise_for_status()
        discovery = discovery_resp.json()
        jwks_url = f'https://auth.worksmobile.com/oauth2/v2.0/certs/{tenant_id}'
        if discovery.get('jwks_uri') != jwks_url:
            raise ValueError('unexpected jwks_uri')
        key = jwt.PyJWKClient(jwks_url).get_signing_key_from_jwt(id_token).key
        claims = jwt.decode(id_token, key, algorithms=['RS256'],
                            audience=client_id, issuer=discovery['issuer'],
                            options={'require': ['iss', 'sub', 'aud', 'iat', 'exp']})
        if not secrets.compare_digest(str(claims.get('nonce', '')), saved_nonce):
            raise ValueError('nonce mismatch')
        user_id = claims['sub']
        if not isinstance(user_id, str) or not user_id:
            raise ValueError('missing user ID')
    except (requests.RequestException, jwt.PyJWTError, ValueError, KeyError) as exc:
        raise HTTPException(401, 'LINE WORKS認証の検証に失敗しました') from exc
    request.session.clear()
    request.session['user_id'] = user_id
    return RedirectResponse('/apply', status_code=303)


@router.get('/me')
def me(request: Request):
    user_id = request.session.get('user_id')
    if not user_id:
        raise HTTPException(401, 'ログインが必要です')
    return {'user_id': user_id}


@router.post('/logout')
def logout(request: Request):
    request.session.clear()
    return {'status': 'ok'}
