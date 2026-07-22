"""RAG readiness and status endpoints."""

from fastapi import APIRouter

from app.rag.services.rag_runtime import rag_runtime
from app.schemas.base import Success

router = APIRouter(tags=["rag"])


@router.get("/rag/status")
async def rag_status():
    """Report RAG subsystem health — does not require authentication."""
    return Success(data=await rag_runtime.status_with_freshness())
