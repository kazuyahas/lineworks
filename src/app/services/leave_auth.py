"""The JWT must be issued by your trusted login backend, NEVER by the browser.
Configure LEAVE_JWT_SECRET, LEAVE_JWT_ISSUER and LEAVE_JWT_AUDIENCE.
The LINE WORKS user ID is the signed `sub` claim.
"""
import os
import jwt
from fastapi import Header, HTTPException

def current_user(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.startswith('Bearer '):
        raise HTTPException(401, 'ログインが必要です')
    secret = os.getenv('LEAVE_JWT_SECRET')
    issuer = os.getenv('LEAVE_JWT_ISSUER')
    audience = os.getenv('LEAVE_JWT_AUDIENCE')
    if not all((secret, issuer, audience)):
        raise HTTPException(503, '認証設定が未完了です')
    try:
        claims = jwt.decode(authorization[7:], secret, algorithms=['HS256'], issuer=issuer,
                            audience=audience, options={'require': ['sub','exp','iat','iss','aud']})
        sub = claims['sub']
        if not isinstance(sub, str) or not sub.strip():
            raise ValueError('missing subject')
        return sub
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(401, '認証情報が無効です')
