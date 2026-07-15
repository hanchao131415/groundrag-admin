import asyncio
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
            {"old_password": "two", "confirm_password": "confirm-one", "safe": "yes"},
            (
                {"NEW_PASSWORD": "three", "confirmPassword": "confirm-two"},
                {
                    "token": "four",
                    "CONFIRM_PASSWORD": "confirm-three",
                    "CoNfIrM-PaSsWoRd": "confirm-four",
                },
            ),
        ],
        "auth": {"access_token": "five", "secret": "six", "api_key": "seven"},
        "safe_password_hint": "visible",
    }
    original = deepcopy(source)

    result = AuditPolicy().redact(source)

    assert result == {
        "name": "kept",
        "Password": "[REDACTED]",
        "nested": [
            {"old_password": "[REDACTED]", "confirm_password": "[REDACTED]", "safe": "yes"},
            (
                {"NEW_PASSWORD": "[REDACTED]", "confirmPassword": "[REDACTED]"},
                {
                    "token": "[REDACTED]",
                    "CONFIRM_PASSWORD": "[REDACTED]",
                    "CoNfIrM-PaSsWoRd": "[REDACTED]",
                },
            ),
        ],
        "auth": {
            "access_token": "[REDACTED]",
            "secret": "[REDACTED]",
            "api_key": "[REDACTED]",
        },
        "safe_password_hint": "visible",
    }
    assert source == original
    assert result is not source
    assert result["nested"] is not source["nested"]


@pytest.mark.parametrize(
    "field_name",
    [
        "password_confirmation",
        "confirmation_password",
        "passwordConfirmation",
        "Confirmation-Password",
        "PaSsWoRd.CoNfIrMaTiOn",
    ],
)
def test_audit_policy_redacts_confirmation_password_order_variants(field_name):
    assert AuditPolicy().redact({field_name: "secret"}) == {field_name: "[REDACTED]"}


@pytest.mark.parametrize(
    "field_name",
    ["safe_password_hint", "password_policy", "confirmation_message", "password_confirmation_status"],
)
def test_audit_policy_does_not_overredact_non_secret_fields(field_name):
    assert AuditPolicy().redact({field_name: "visible"}) == {field_name: "visible"}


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
async def test_skipped_streaming_route_relays_first_chunk_before_stream_completion(monkeypatch):
    release_stream = asyncio.Event()
    first_chunk_sent = asyncio.Event()
    sent = []

    async def stream():
        yield b"first"
        await release_stream.wait()
        yield b"second"

    async def app(scope, receive, send):
        await StreamingResponse(stream())(scope, receive, send)

    middleware = HttpAuditLogMiddleware(
        app,
        methods=["POST"],
        exclude_paths=["/api/v1/rag/chat"],
    )

    async def forbidden(*_args, **_kwargs):
        pytest.fail("excluded streaming route entered the audit path")

    monkeypatch.setattr(middleware, "get_response_body", forbidden)
    monkeypatch.setattr(AuditLog, "create", forbidden)

    request_seen = False

    async def receive():
        nonlocal request_seen
        if not request_seen:
            request_seen = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await asyncio.Event().wait()

    async def send(message):
        sent.append(message)
        if message["type"] == "http.response.body" and message.get("body") == b"first":
            first_chunk_sent.set()

    task = asyncio.create_task(middleware(make_request("/api/v1/rag/chat").scope, receive, send))
    try:
        await asyncio.wait_for(first_chunk_sent.wait(), timeout=1)
        assert task.done() is False
        assert [message.get("body") for message in sent if message["type"] == "http.response.body"] == [b"first"]
    finally:
        release_stream.set()
        await asyncio.wait_for(task, timeout=1)

    assert [message.get("body") for message in sent if message["type"] == "http.response.body"] == [
        b"first",
        b"second",
        b"",
    ]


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

    # 登录、文档、健康检查、RAG 状态/追踪(诊断端点)不打审计日志;
    # chat / documents 等业务写操作必须审计,故不在排除集合内。
    assert set(audit.kwargs["exclude_paths"]) >= {
        "/api/v1/base/access_token",
        "/docs",
        "/openapi.json",
        "/api/v1/health",
        "/api/v1/rag/status",
        "/api/v1/rag/traces",
    }
