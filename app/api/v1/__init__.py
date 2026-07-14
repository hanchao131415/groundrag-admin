from fastapi import APIRouter

from app.core.dependency import DependPermission
from app.rag.api import document_router, indexing_router, knowledge_router, search_router, stats_router, status_router, traces_router

from .apis import apis_router
from .auditlog import auditlog_router
from .base import base_router
from .depts import depts_router
from .health import health_router
from .menus import menus_router
from .roles import roles_router
from .users import users_router

v1_router = APIRouter()

v1_router.include_router(health_router, prefix="/health", tags=["health"])
v1_router.include_router(base_router, prefix="/base")
v1_router.include_router(users_router, prefix="/user", dependencies=[DependPermission])
v1_router.include_router(roles_router, prefix="/role", dependencies=[DependPermission])
v1_router.include_router(menus_router, prefix="/menu", dependencies=[DependPermission])
v1_router.include_router(apis_router, prefix="/api", dependencies=[DependPermission])
v1_router.include_router(depts_router, prefix="/dept", dependencies=[DependPermission])
v1_router.include_router(auditlog_router, prefix="/auditlog", dependencies=[DependPermission])
v1_router.include_router(knowledge_router, prefix="/rag/knowledge-bases", tags=["rag-knowledge-bases"])
v1_router.include_router(search_router, prefix="", tags=["rag-search", "rag-chat"])
v1_router.include_router(status_router, prefix="", tags=["rag-status"])
v1_router.include_router(indexing_router, prefix="", tags=["rag-indexing"])
v1_router.include_router(stats_router, prefix="", tags=["rag-stats"])
v1_router.include_router(traces_router, prefix="", tags=["rag-traces"])
v1_router.include_router(document_router, prefix="/rag/documents", tags=["rag-documents"])
