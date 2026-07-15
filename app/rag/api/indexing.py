"""Index building API — orchestrates the full RAG indexing pipeline."""

from fastapi import APIRouter

from app.core.dependency import DependPermission
from app.rag.services.rag_runtime import rag_runtime
from app.schemas.base import Success

router = APIRouter(dependencies=[DependPermission], tags=["rag-indexing"])


@router.post("/rag/index/build", summary="Build or rebuild the FAISS index from source documents")
async def build_index():
    """Parse, chunk, embed, and index all documents in RAG_DATA_PATH."""
    result = await rag_runtime.build_index()
    return Success(data=result)


@router.get("/rag/index/info", summary="Current index state")
async def index_info():
    return Success(data=rag_runtime.index_info())
