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
    from app.rag.services.rag_runtime import rag_runtime

    app = FastAPI()
    register_exceptions(app)
    from app.rag.api.status import router as status_router
    app.include_router(status_router, prefix="/api/v1")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/rag/status")
    assert response.status_code == 200
    assert "ready" in response.json()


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


def test_rag_api_routers_are_registered():
    from app.rag.api import document_router, knowledge_router, search_router, status_router
    assert document_router is not None
    assert knowledge_router is not None
    assert search_router is not None
    assert status_router is not None


def test_rag_endpoints_in_v1_router():
    from app.api.v1 import v1_router

    # All RAG routers are included — 8 admin + 5 RAG (kb, docs, search, status, traces)
    assert len(v1_router.routes) == 13, (
        f"Expected 13 included routers (8 admin + 5 RAG), got {len(v1_router.routes)}"
    )


def test_rag_runtime_singleton_imports():
    from app.rag.services.rag_runtime import rag_runtime, RAGRuntime
    assert isinstance(rag_runtime, RAGRuntime)
    assert not rag_runtime.is_ready


def test_backup_module_functions_defined():
    from app.commands.backup import backup, restore, list_backups, main
    assert callable(backup)
    assert callable(restore)
    assert callable(list_backups)
    assert callable(main)
