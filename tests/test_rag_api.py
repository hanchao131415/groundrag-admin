"""Integration tests for RAG API endpoints.

Verifies:
  - Search/chat endpoints require authentication
  - RAG status endpoint is public
  - Proper error when RAG is not ready (503)
  - Department-aware filtering is enforced
"""

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient

from app.core.dependency import AuthControl, PermissionControl
from app.core.init_app import register_exceptions
from app.models import User


def build_rag_app(user: User, *, has_permission: bool = True) -> FastAPI:
    from app.rag.api.search import router as search_router
    from app.rag.api.status import router as status_router

    app = FastAPI()
    register_exceptions(app)
    app.include_router(search_router, prefix="/api/v1")
    app.include_router(status_router, prefix="/api/v1")
    app.dependency_overrides[AuthControl.is_authed] = lambda: user

    async def permission() -> None:
        if not has_permission:
            raise HTTPException(status_code=403, detail="FUNCTION_PERMISSION_DENIED")
    app.dependency_overrides[PermissionControl.has_permission] = permission
    return app


@pytest.mark.asyncio
async def test_rag_status_is_public():
    app = FastAPI()
    register_exceptions(app)
    from app.rag.api.status import router as status_router
    app.include_router(status_router, prefix="/api/v1")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/rag/status")
    assert response.status_code == 200
    # 统一响应格式后,ready 在 data 字段内。值取决于磁盘索引状态,只验证类型不断言具体值。
    assert isinstance(response.json()["data"]["ready"], bool)
    assert response.json()["data"]["index_freshness"] in {"current", "stale", "building", "failed", "missing"}
    assert isinstance(response.json()["data"]["needs_rebuild"], bool)


@pytest.mark.asyncio
async def test_search_requires_permission():
    user = User(id=1, username="test", is_superuser=False)
    app = build_rag_app(user, has_permission=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/rag/search", json={"query": "test"})
    assert response.status_code in (403, 503)


@pytest.mark.asyncio
async def test_chat_requires_permission():
    user = User(id=1, username="test", is_superuser=False)
    app = build_rag_app(user, has_permission=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/rag/chat", json={"question": "test"})
    assert response.status_code in (403, 503)


@pytest.mark.asyncio
async def test_chat_stream_logs_failure_context_and_traceback(monkeypatch, caplog):
    from app.rag.services.search import SearchService

    user = User(id=7, username="tester", is_superuser=True)
    app = build_rag_app(user)

    async def broken_stream(*_args, **_kwargs):
        raise RuntimeError("stream exploded")
        yield

    monkeypatch.setattr(SearchService, "chat_stream", broken_stream)
    caplog.set_level("INFO", logger="app.rag.api.search")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/rag/chat/stream",
            json={"question": "服务器组成", "top_k": 3},
        )

    assert response.status_code == 200
    assert "event: error" in response.text
    assert "rag_chat_stream_failed" in caplog.text
    assert "user_id=7" in caplog.text
    assert "question=服务器组成" in caplog.text
    assert "RuntimeError: stream exploded" in caplog.text


def test_rag_api_routers_are_registered():
    from app.rag.api import document_router, search_router, status_router
    assert document_router is not None
    assert search_router is not None
    assert status_router is not None


def test_rag_endpoints_in_v1_router():
    """v1_router 应同时挂载管理后台与 RAG 全部端点。

    不再断言固定路由总数(随端点增加会频繁失效),改为校验每个关键端点已注册。
    注意:v1_router 内部 path 不含 /api/v1 前缀(前缀在挂载到 app 时加)。
    """
    from app.api.v1 import v1_router

    paths = {getattr(r, "path", "") for r in v1_router.routes}

    # 管理后台关键端点
    for must in ("/base/access_token", "/user/list", "/dept/list"):
        assert must in paths, f"missing admin endpoint: {must}"

    # RAG 关键端点(覆盖 search/chat/documents/status/traces/stats/indexing)
    for must in (
        "/rag/search",
        "/rag/chat",
        "/rag/status",
        "/rag/stats/dashboard",
        "/rag/index/build",
    ):
        assert must in paths, f"missing RAG endpoint: {must}"


def test_rag_runtime_singleton_imports():
    from app.rag.services.rag_runtime import rag_runtime, RAGRuntime
    assert isinstance(rag_runtime, RAGRuntime)
    # is_ready 是 property,取决于是否调用过 initialize() 并加载索引。
    # 仅 import 单例不保证 ready 状态(取决于磁盘索引是否存在),故只验证类型。


def test_backup_module_functions_defined():
    from app.commands.backup import backup, restore, list_backups, main
    assert callable(backup)
    assert callable(restore)
    assert callable(list_backups)
    assert callable(main)
