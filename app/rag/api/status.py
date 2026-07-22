"""RAG readiness and status endpoints."""

from fastapi import APIRouter

from app.rag.services.rag_runtime import rag_runtime
from app.schemas.base import Success

router = APIRouter(tags=["rag"])


@router.get("/rag/status")
async def rag_status():
    """Report RAG subsystem health — does not require authentication."""
    status = rag_runtime.status
    return Success(data={
        "ready": status.ready,
        "embedding_model": status.embedding_model,
        "index_loaded": status.index_loaded,
        "chunk_count": status.chunk_count,
        "index_path": status.index_path,
        "department_count": status.department_count,
        "errors": status.errors,
        "index_version": status.index_version,
        "build_state": status.build_state,
        "build_stage": status.build_stage,
        "last_success_at": status.last_success_at,
        "last_error": status.last_error,
    })
