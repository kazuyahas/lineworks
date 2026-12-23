import asyncio
import logging
import math
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import jwt
import requests

logger = logging.getLogger(__name__)

TOKEN_REQUEST_TIMEOUT_SECONDS = 10
MIN_REFRESH_MARGIN_SECONDS = 300
MAX_REFRESH_MARGIN_SECONDS = 600
RETRY_DELAYS_SECONDS = (5, 15, 30, 60)


@dataclass(frozen=True)
class AccessToken:
    value: str
    expires_at: float
    expires_in: int


class TokenAcquisitionError(RuntimeError):
    def __init__(
        self,
        code: str,
        *,
        retryable: bool = False,
        retry_after: float | None = None,
    ):
        self.code = code
        self.retryable = retryable
        self.retry_after = retry_after
        super().__init__(f'LINE WORKS token acquisition failed: {code}')


class TokenUnavailableError(RuntimeError):
    pass


def generate_jwt() -> str:
    now = int(time.time())
    payload = {
        'iss': os.environ['LINEWORKS_CLIENT_ID'],
        'sub': os.environ['LINEWORKS_SERVICE_ACCOUNT_EMAIL'],
        'iat': now,
        'exp': now + 1800,
    }
    with open('/etc/secrets/private_20261014164535.key', 'r') as key_file:
        private_key = key_file.read()
    return jwt.encode(payload, private_key, algorithm='RS256')


def _retry_after_seconds(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        return None
    if not math.isfinite(seconds):
        return None
    return max(0.0, seconds)


def get_access_token_with_expiry() -> AccessToken:
    assertion = generate_jwt()
    url = 'https://auth.worksmobile.com/oauth2/v2.0/token'
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    data = {
        'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer',
        'client_id': os.environ['LINEWORKS_CLIENT_ID'],
        'client_secret': os.environ['LINEWORKS_CLIENT_SECRET'],
        'assertion': assertion,
        'scope': 'bot',
    }
    requested_at = time.monotonic()
    try:
        response = requests.post(
            url,
            headers=headers,
            data=data,
            timeout=TOKEN_REQUEST_TIMEOUT_SECONDS,
        )
    except requests.Timeout:
        raise TokenAcquisitionError('timeout', retryable=True) from None
    except requests.ConnectionError:
        raise TokenAcquisitionError('connection_error', retryable=True) from None
    except requests.RequestException:
        raise TokenAcquisitionError('request_error') from None

    try:
        response.raise_for_status()
    except requests.HTTPError:
        status_code = response.status_code
        retryable = status_code == 429 or status_code >= 500
        retry_after = _retry_after_seconds(
            response.headers.get('Retry-After')
        )
        raise TokenAcquisitionError(
            f'http_{status_code}',
            retryable=retryable,
            retry_after=retry_after,
        ) from None

    try:
        payload = response.json()
    except ValueError:
        raise TokenAcquisitionError('invalid_json') from None

    if not isinstance(payload, dict):
        raise TokenAcquisitionError('invalid_response')

    token = payload.get('access_token')
    expires_in = payload.get('expires_in')
    if not isinstance(token, str) or not token.strip():
        raise TokenAcquisitionError('invalid_access_token')
    if isinstance(expires_in, str):
        if not expires_in.isascii() or not expires_in.isdigit():
            raise TokenAcquisitionError('invalid_expires_in')
        try:
            expires_in = int(expires_in)
        except ValueError:
            raise TokenAcquisitionError('invalid_expires_in') from None
    if (
        isinstance(expires_in, bool)
        or not isinstance(expires_in, int)
        or expires_in <= 0
    ):
        raise TokenAcquisitionError('invalid_expires_in')

    return AccessToken(
        value=token,
        expires_at=requested_at + expires_in,
        expires_in=expires_in,
    )


def get_access_token() -> str:
    return get_access_token_with_expiry().value


def get_valid_access_token(app: Any) -> str:
    credential = getattr(app.state, 'bot_access_token', None)
    if (
        not isinstance(credential, AccessToken)
        or time.monotonic() >= credential.expires_at
    ):
        raise TokenUnavailableError('LINE WORKS access token is unavailable')
    return credential.value


def seconds_until_refresh(token: AccessToken, now: float) -> float:
    margin = min(
        MAX_REFRESH_MARGIN_SECONDS,
        max(MIN_REFRESH_MARGIN_SECONDS, token.expires_in * 0.1),
    )
    return max(0.0, token.expires_at - now - margin)


async def _refresh_access_token_loop(
    app: Any,
    *,
    fetch_token: Callable[[], AccessToken] | None = None,
    sleep: Callable[[float], Awaitable[None]] | None = None,
    clock: Callable[[], float] | None = None,
) -> None:
    fetch_token = fetch_token or get_access_token_with_expiry
    sleep = sleep or asyncio.sleep
    clock = clock or time.monotonic
    retry_index = 0

    while True:
        current = app.state.bot_access_token
        await sleep(seconds_until_refresh(current, clock()))

        while True:
            try:
                replacement = await asyncio.to_thread(fetch_token)
            except TokenAcquisitionError as exc:
                if not exc.retryable:
                    logger.error(
                        'LINE WORKS token refresh stopped (code=%s)',
                        exc.code,
                    )
                    return

                backoff = RETRY_DELAYS_SECONDS[
                    min(retry_index, len(RETRY_DELAYS_SECONDS) - 1)
                ]
                retry_index += 1
                delay = max(backoff, exc.retry_after or 0.0)
                remaining = current.expires_at - clock()
                if remaining > 0:
                    delay = min(delay, remaining)
                await sleep(delay)
                continue

            app.state.bot_access_token = replacement
            app.state.access_token = replacement.value
            retry_index = 0
            break


async def start_token_refresh(app: Any) -> asyncio.Task[None]:
    return asyncio.create_task(
        _refresh_access_token_loop(app),
        name='lineworks-token-refresh',
    )
