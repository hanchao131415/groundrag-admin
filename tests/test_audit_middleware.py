from copy import deepcopy
import json

import pytest
from fastapi import FastAPI
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse

from app.core.init_app import make_middlewares
from app.core.middlewares import AuditPolicy, HttpAuditLogMiddleware
from app.models.admin import AuditLog


def make_request(path: str, method: str = "POST") -> Request:
    return Request(
        {
            "type": "http",
            "method": method,
            "path": path,
            "headers": [],
            "query_string": b"",
            "server": ("testserver", 80),
            "client": ("testclient", 1),
            "scheme": "http",
            "app": FastAPI(),
        }
    )


def test_audit_policy_skips_prefix_at_path_boundaries_only():
    policy = AuditPolicy(excluded_prefixes=("/api/v1/rag/chat",))

    assert policy.should_skip("POST", "/api/v1/rag/chat") is True
    assert policy.should_skip("POST", "/api/v1/rag/chat/session/1") is True
    assert policy.should_skip("POST", "/api/v1/rag/chatty") is False
    assert policy.should_skip("POST", "/api/v1/other") is False


def test_audit_policy_recursively_redacts_without_mutating_source():
    source = {
        "name": "kept",
        "Password": "one",
        "nested": [
            {"old_password": "two", "safe": "yes"},
            ({"NEW_PASSWORD": "three"}, {"token": "four"}),
        ],
        "auth": {"access_token": "five", "secret": "six", "api_key": "seven"},
    }
    original = deepcopy(source)

    result = AuditPolicy().redact(source)

    assert result == {
        "name": "kept",
        "Password": "[REDACTED]",
        "nested": [
            {"old_password": "[REDACTED]", "safe": "yes"},
            ({"NEW_PASSWORD": "[REDACTED]"}, {"token": "[REDACTED]"}),
        ],
        "auth": {
            "access_token": "[REDACTED]",
            "secret": "[REDACTED]",
            "api_key": "[REDACTED]",
        },
    }
    assert source == original
    assert result is not source
    assert result["nested"] is not source["nested"]


@pytest.mark.asyncio
async def test_skipped_streaming_route_delegates_before_any_audit_body_access(monkeypatch):
    consumed = 0
    call_next_count = 0

    async def stream():
        nonlocal consumed
        consumed += 1
        yield b"first"

    async def call_next(_request):
        nonlocal call_next_count
        call_next_count += 1
        return StreamingResponse(stream())

    middleware = HttpAuditLogMiddleware(
        lambda scope, receive, send: None,
        methods=["POST"],
        exclude_paths=["/api/v1/rag/chat"],
    )

    async def forbidden(*_args, **_kwargs):
        pytest.fail("skipped route entered the audit path")

    monkeypatch.setattr(middleware, "before_request", forbidden)
    monkeypatch.setattr(middleware, "get_response_body", forbidden)
    monkeypatch.setattr(AuditLog, "create", forbidden)

    response = await middleware.dispatch(make_request("/api/v1/rag/chat"), call_next)

    assert call_next_count == 1
    assert consumed == 0
    assert response.body_iterator is not None
    assert await anext(response.body_iterator) == b"first"
    assert consumed == 1


@pytest.mark.asyncio
async def test_normal_route_persists_recursively_redacted_audit_data(monkeypatch):
    created = []
    middleware = HttpAuditLogMiddleware(
        lambda scope, receive, send: None,
        methods=["POST"],
        exclude_paths=[],
    )
    request_body = json.dumps(
        {
            "name": "kept",
            "nested": {"password": "request-secret", "items": [{"token": "request-token"}]},
        }
    ).encode()
    received = False

    async def receive():
        nonlocal received
        if received:
            return {"type": "http.request", "body": b"", "more_body": False}
        received = True
        return {"type": "http.request", "body": request_body, "more_body": False}

    scope = dict(make_request("/api/v1/example").scope)
    scope["headers"] = [(b"content-type", b"application/json")]
    request = Request(scope, receive)

    async def create(**data):
        created.append(data)

    monkeypatch.setattr(AuditLog, "create", create)

    async def call_next(_request):
        return JSONResponse(
            {"data": {"api_key": "response-secret", "profile": {"name": "kept", "secret": "hidden"}}}
        )

    await middleware.dispatch(request, call_next)

    assert created[0]["request_args"] == {
        "name": "kept",
        "nested": {"password": "[REDACTED]", "items": [{"token": "[REDACTED]"}]},
    }
    assert created[0]["response_body"] == {
        "data": {"api_key": "[REDACTED]", "profile": {"name": "kept", "secret": "[REDACTED]"}}
    }


def test_audit_middleware_registers_sensitive_and_streaming_exclusions():
    audit = next(item for item in make_middlewares() if item.cls is HttpAuditLogMiddleware)

    assert set(audit.kwargs["exclude_paths"]) >= {
        "/api/v1/base/access_token",
        "/docs",
        "/openapi.json",
        "/api/v1/health",
        "/api/v1/rag/documents",
        "/api/v1/rag/chat",
    }
