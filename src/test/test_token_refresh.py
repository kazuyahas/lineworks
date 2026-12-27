import asyncio
import os
import time
from types import SimpleNamespace

import pytest
import requests
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

os.environ.setdefault('SESSION_SECRET', 'token-refresh-test-only')

from app import main
from app.routers import admin_menu
from app.services import auth, bot


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=''):
        self.status_code = status_code
        self.payload = payload or {}
        self.text = text
        self.headers = {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(
                f'HTTP {self.status_code}',
                response=self,
            )

    def json(self):
        return self.payload


def fake_token(value='test-access-token', expires_in=3600):
    return auth.AccessToken(
        value=value,
        expires_at=time.monotonic() + expires_in,
        expires_in=expires_in,
    )


@pytest.fixture(autouse=True)
def token_environment(monkeypatch):
    monkeypatch.setenv('LINEWORKS_CLIENT_ID', 'test-client-id')
    monkeypatch.setenv('LINEWORKS_CLIENT_SECRET', 'test-client-secret')
    monkeypatch.setenv(
        'LINEWORKS_SERVICE_ACCOUNT_EMAIL',
        'test-service-account@example.invalid',
    )


@pytest.mark.parametrize(
    ('expires_in', 'expected_expires_in'),
    [(3600, 3600), (86400, 86400), ('3600', 3600), ('86400', 86400)],
)
def test_access_token_response_parses_expiry_seconds(
    monkeypatch, expires_in, expected_expires_in
):
    monkeypatch.setattr(auth, 'generate_jwt', lambda: 'test-assertion')
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(
            payload={
                'access_token': 'test-access-token',
                'expires_in': expires_in,
            }
        )

    monkeypatch.setattr(auth.requests, 'post', post)
    before = time.monotonic()
    credential = auth.get_access_token_with_expiry()
    after = time.monotonic()

    assert credential.value == 'test-access-token'
    assert credential.expires_in == expected_expires_in
    assert isinstance(credential.expires_in, int)
    assert (
        before + expected_expires_in
        <= credential.expires_at
        <= after + expected_expires_in
    )
    assert len(calls) == 1
    assert calls[0][1]['timeout'] == auth.TOKEN_REQUEST_TIMEOUT_SECONDS
    assert calls[0][1]['data']['grant_type'] == (
        'urn:ietf:params:oauth:grant-type:jwt-bearer'
    )


def test_get_access_token_keeps_string_return_type(monkeypatch):
    monkeypatch.setattr(
        auth,
        'get_access_token_with_expiry',
        lambda: fake_token(),
    )

    result = auth.get_access_token()

    assert result == 'test-access-token'
    assert isinstance(result, str)


@pytest.mark.parametrize(
    'payload',
    [
        {},
        {'access_token': 'token'},
        {'access_token': '', 'expires_in': 3600},
    ],
)
def test_invalid_token_response_is_rejected(monkeypatch, payload):
    monkeypatch.setattr(auth, 'generate_jwt', lambda: 'test-assertion')
    monkeypatch.setattr(
        auth.requests,
        'post',
        lambda *_args, **_kwargs: FakeResponse(payload=payload),
    )

    with pytest.raises(auth.TokenAcquisitionError):
        auth.get_access_token_with_expiry()


@pytest.mark.parametrize(
    'expires_in',
    [None, 0, -1, True, False, '', 'abc', '0', '-1', '3600.5', 3600.5],
)
def test_invalid_expires_in_is_rejected_with_specific_code(
    monkeypatch, expires_in
):
    monkeypatch.setattr(auth, 'generate_jwt', lambda: 'test-assertion')
    monkeypatch.setattr(
        auth.requests,
        'post',
        lambda *_args, **_kwargs: FakeResponse(
            payload={
                'access_token': 'test-access-token',
                'expires_in': expires_in,
            }
        ),
    )

    with pytest.raises(auth.TokenAcquisitionError) as error:
        auth.get_access_token_with_expiry()

    assert error.value.code == 'invalid_expires_in'


@pytest.mark.parametrize(
    ('status_code', 'retryable'),
    [
        (400, False),
        (401, False),
        (429, True),
        (500, True),
        (503, True),
    ],
)
def test_token_http_errors_are_classified(
    monkeypatch, status_code, retryable
):
    monkeypatch.setattr(auth, 'generate_jwt', lambda: 'test-assertion')
    monkeypatch.setattr(
        auth.requests,
        'post',
        lambda *_args, **_kwargs: FakeResponse(status_code=status_code),
    )

    with pytest.raises(auth.TokenAcquisitionError) as error:
        auth.get_access_token_with_expiry()

    assert error.value.retryable is retryable
    assert error.value.code == f'http_{status_code}'


def test_token_timeout_is_retryable_and_sanitized(monkeypatch, caplog):
    monkeypatch.setattr(auth, 'generate_jwt', lambda: 'test-assertion')

    def post(*_args, **_kwargs):
        raise requests.Timeout('test-client-secret test-access-token')

    monkeypatch.setattr(auth.requests, 'post', post)

    with pytest.raises(auth.TokenAcquisitionError) as error:
        auth.get_access_token_with_expiry()

    assert error.value.retryable
    assert error.value.code == 'timeout'
    assert 'test-client-secret' not in caplog.text
    assert 'test-access-token' not in caplog.text


def test_token_connection_error_is_retryable_and_sanitized(
    monkeypatch, caplog
):
    monkeypatch.setattr(auth, 'generate_jwt', lambda: 'test-assertion')

    def post(*_args, **_kwargs):
        raise requests.ConnectionError(
            'test-client-secret test-access-token'
        )

    monkeypatch.setattr(auth.requests, 'post', post)

    with pytest.raises(auth.TokenAcquisitionError) as error:
        auth.get_access_token_with_expiry()

    assert error.value.retryable
    assert error.value.code == 'connection_error'
    assert 'test-client-secret' not in caplog.text
    assert 'test-access-token' not in caplog.text


@pytest.mark.parametrize(
    ('expires_in', 'expected_delay'),
    [(3600, 3240), (86400, 85800)],
)
def test_refresh_delay_uses_token_expiry(expires_in, expected_delay):
    credential = auth.AccessToken(
        value='test-token',
        expires_at=float(expires_in),
        expires_in=expires_in,
    )

    assert auth.seconds_until_refresh(credential, now=0.0) == expected_delay


def test_refresh_loop_updates_token_and_retries_transient_error():
    app = SimpleNamespace(
        state=SimpleNamespace(
            access_token='old-test-token',
            bot_access_token=auth.AccessToken(
                value='old-test-token',
                expires_at=3600.0,
                expires_in=3600,
            ),
        )
    )
    now = [0.0]
    delays = []
    fetch_count = 0

    async def fake_sleep(delay):
        delays.append(delay)
        now[0] += delay
        if len(delays) == 3:
            raise asyncio.CancelledError

    def fetch_token():
        nonlocal fetch_count
        fetch_count += 1
        if fetch_count == 1:
            raise auth.TokenAcquisitionError(
                'timeout',
                retryable=True,
            )
        return auth.AccessToken(
            value='new-test-token',
            expires_at=now[0] + 3600,
            expires_in=3600,
        )

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            auth._refresh_access_token_loop(
                app,
                fetch_token=fetch_token,
                sleep=fake_sleep,
                clock=lambda: now[0],
            )
        )

    assert delays == [3240, 5, 3240]
    assert fetch_count == 2
    assert app.state.access_token == 'new-test-token'
    assert app.state.bot_access_token.value == 'new-test-token'


def test_permanent_refresh_error_stops_without_logging_secrets(caplog):
    app = SimpleNamespace(
        state=SimpleNamespace(
            access_token='test-access-token',
            bot_access_token=auth.AccessToken(
                value='test-access-token',
                expires_at=3600.0,
                expires_in=3600,
            ),
        )
    )

    async def fake_sleep(_delay):
        return None

    def fetch_token():
        raise auth.TokenAcquisitionError('http_401')

    asyncio.run(
        auth._refresh_access_token_loop(
            app,
            fetch_token=fetch_token,
            sleep=fake_sleep,
            clock=lambda: 0.0,
        )
    )

    assert 'http_401' in caplog.text
    assert 'test-access-token' not in caplog.text


def test_lifespan_initializes_token_and_stops_refresh_task(monkeypatch):
    credential = fake_token()
    monkeypatch.setattr(
        main,
        'get_access_token_with_expiry',
        lambda: credential,
    )
    lifespan_app = FastAPI(lifespan=main.lifespan)
    lifespan_app.add_api_route('/health', main.health_check)

    with TestClient(lifespan_app) as client:
        assert client.get('/health').json() == {'status': 'ok'}
        assert lifespan_app.state.access_token == credential.value
        task = lifespan_app.state.token_refresh_task
        assert not task.done()

    assert task.done()
    assert task.cancelled()


def test_expired_token_is_not_returned():
    app = SimpleNamespace(
        state=SimpleNamespace(
            bot_access_token=auth.AccessToken(
                value='expired-test-token',
                expires_at=time.monotonic() - 1,
                expires_in=3600,
            )
        )
    )

    with pytest.raises(auth.TokenUnavailableError):
        auth.get_valid_access_token(app)


def test_admin_menu_maps_unavailable_token_to_503(monkeypatch):
    app = SimpleNamespace(
        state=SimpleNamespace(
            bot_access_token=auth.AccessToken(
                value='expired-test-token',
                expires_at=time.monotonic() - 1,
                expires_in=3600,
            )
        )
    )
    request = SimpleNamespace(app=app)
    monkeypatch.setattr(
        admin_menu,
        'register_persistent_menu',
        lambda *_args: pytest.fail('expired token must not be sent'),
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(admin_menu.register_menu(request))

    assert error.value.status_code == 503


@pytest.mark.parametrize(
    ('function', 'bot_number_variable'),
    [
        (bot.register_persistent_menu, 'LINEWORKS_BOT_NO'),
        (bot.start_work_persistent_menu, '13353898'),
    ],
)
def test_bot_api_401_is_returned_without_retry(
    monkeypatch, function, bot_number_variable
):
    monkeypatch.setenv(bot_number_variable, 'test-bot-number')
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(
            status_code=401,
            text='unauthorized',
        )

    monkeypatch.setattr(bot.requests, 'post', post)

    result = function({'content': {}}, 'test-access-token')

    assert result == (401, 'unauthorized')
    assert len(calls) == 1
    assert calls[0][1]['timeout'] == 10
    assert calls[0][1]['headers']['Authorization'] == (
        'Bearer test-access-token'
    )


def test_admin_menu_maps_bot_timeout_to_502(monkeypatch):
    app = SimpleNamespace(
        state=SimpleNamespace(bot_access_token=fake_token())
    )
    request = SimpleNamespace(app=app)

    def register(*_args):
        raise requests.Timeout('test-access-token')

    monkeypatch.setattr(admin_menu, 'register_persistent_menu', register)

    with pytest.raises(HTTPException) as error:
        asyncio.run(admin_menu.register_menu(request))

    assert error.value.status_code == 502
    assert 'test-access-token' not in str(error.value.detail)
