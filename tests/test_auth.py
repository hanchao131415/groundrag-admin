from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.api.v1.base.base import login_access_token
from app.controllers.user import user_controller
from app.core.dependency import AuthControl, decode_access_token
from app.core.middlewares import HttpAuditLogMiddleware
from app.models import User
from app.schemas.login import CredentialsSchema
from app.settings import settings


ERROR_DETAIL = "Invalid or expired access token"


def _token(*, sub: str = "1", expires_delta: timedelta = timedelta(minutes=5), **claims) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": sub,
            "username": "admin",
            "is_superuser": True,
            "iat": now,
            "exp": now + expires_delta,
            **claims,
        },
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


def test_decode_access_token_returns_valid_payload():
    payload = decode_access_token(_token(), settings.SECRET_KEY, settings.JWT_ALGORITHM)

    assert payload["sub"] == "1"
    assert payload["username"] == "admin"
    assert payload["is_superuser"] is True
    assert "iat" in payload
    assert "exp" in payload


@pytest.mark.parametrize(
    "token",
    ["not-a-jwt", pytest.param(_token(expires_delta=timedelta(seconds=-1)), id="expired")],
)
def test_decode_access_token_rejects_invalid_or_expired_tokens(token):
    with pytest.raises(HTTPException) as exc_info:
        decode_access_token(token, settings.SECRET_KEY, settings.JWT_ALGORITHM)

    assert exc_info.value.status_code == 401
    assert exc_info.value.detail == ERROR_DETAIL


def test_decode_access_token_rejects_token_missing_issued_at_claim():
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": "1", "exp": now + timedelta(minutes=5)},
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )

    with pytest.raises(HTTPException) as exc_info:
        decode_access_token(token, settings.SECRET_KEY, settings.JWT_ALGORITHM)

    assert exc_info.value.status_code == 401
    assert exc_info.value.detail == ERROR_DETAIL


def test_literal_dev_token_has_no_bypass():
    with pytest.raises(HTTPException) as exc_info:
        decode_access_token("dev", settings.SECRET_KEY, settings.JWT_ALGORITHM)

    assert exc_info.value.status_code == 401
    assert exc_info.value.detail == ERROR_DETAIL


def test_auth_dependency_requires_bearer_credentials():
    app = FastAPI()

    @app.get("/protected")
    async def protected(user=Depends(AuthControl.is_authed)):
        return {"id": user.id}

    client = TestClient(app)
    for headers in ({}, {"Authorization": "Basic abc"}):
        response = client.get("/protected", headers=headers)
        assert response.status_code == 401
        assert response.json()["detail"] == "Bearer token required"


@pytest.mark.asyncio
async def test_auth_dependency_reloads_active_user_from_database(monkeypatch):
    expected = object()
    seen = {}

    class Query:
        async def first(self):
            return expected

    def fake_filter(**kwargs):
        seen.update(kwargs)
        return Query()

    monkeypatch.setattr(User, "filter", fake_filter)
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=_token(sub="7", is_superuser=False))

    user = await AuthControl.is_authed(credentials)

    assert user is expected
    assert seen == {"id": 7, "is_active": True}


@pytest.mark.asyncio
@pytest.mark.parametrize("sub", ["7", "missing", "not-an-integer"])
async def test_auth_dependency_rejects_missing_inactive_or_invalid_users(monkeypatch, sub):
    class Query:
        async def first(self):
            return None

    monkeypatch.setattr(User, "filter", lambda **kwargs: Query())
    token = _token(sub=sub)

    with pytest.raises(HTTPException) as exc_info:
        await AuthControl.is_authed(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))

    assert exc_info.value.status_code == 401
    assert exc_info.value.detail == ERROR_DETAIL


@pytest.mark.asyncio
async def test_login_issues_standard_claims_and_auth_reloads_user(monkeypatch):
    class LoginUser:
        id = 12
        username = "admin"
        is_superuser = True

    async def authenticate(_credentials):
        return LoginUser()

    async def update_last_login(_user_id):
        return None

    monkeypatch.setattr(user_controller, "authenticate", authenticate)
    monkeypatch.setattr(user_controller, "update_last_login", update_last_login)
    response = await login_access_token(CredentialsSchema(username="admin", password="secret"))
    body = response.body.decode()
    token = __import__("json").loads(body)["data"]["access_token"]
    claims = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])

    assert claims["sub"] == "12"
    assert isinstance(claims["sub"], str)
    assert isinstance(claims["iat"], int)
    assert isinstance(claims["exp"], int)

    class Query:
        async def first(self):
            return None

    monkeypatch.setattr(User, "filter", lambda **kwargs: Query())
    with pytest.raises(HTTPException):
        await AuthControl.is_authed(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))


@pytest.mark.asyncio
async def test_audit_identity_uses_authorization_bearer_not_custom_token(monkeypatch):
    seen = []

    class AuditUser:
        id = 3
        username = "auditor"

    async def resolve(token):
        seen.append(token)
        return AuditUser()

    monkeypatch.setattr(AuthControl, "resolve_token", resolve)
    middleware = HttpAuditLogMiddleware(lambda scope, receive, send: None, methods=[], exclude_paths=[])
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/example",
        "headers": [(b"authorization", b"Bearer good-token"), (b"token", b"ignored-token")],
        "query_string": b"",
        "server": ("testserver", 80),
        "client": ("testclient", 1),
        "scheme": "http",
        "app": FastAPI(),
    }
    data = await middleware.get_request_log(Request(scope), JSONResponse({}))

    assert seen == ["good-token"]
    assert data["user_id"] == 3
    assert data["username"] == "auditor"


def test_frontend_interceptor_writes_standard_authorization_header_only():
    # 基于 __file__ 定位,不依赖 cwd,CI/IDE 任意启动目录都能跑
    interceptors = Path(__file__).resolve().parents[1] / "web" / "src" / "utils" / "http" / "interceptors.js"
    source = interceptors.read_text(encoding="utf-8")

    assert "config.headers.Authorization = `Bearer ${token}`" in source
    assert "config.headers.token" not in source
