"""RAG search and chat endpoints."""

from fastapi import APIRouter

from app.core.dependency import DependAuth, DependPermission
from app.models import User
from app.rag.schemas.search import ChatRequest, ChatResponse, SearchRequest, SearchResponse
from app.rag.services.search import SearchService

router = APIRouter(dependencies=[DependPermission], tags=["rag-search"])


@router.post("/rag/search", response_model=SearchResponse, summary="Department-scoped knowledge search")
async def search_knowledge(data: SearchRequest, current_user: User = DependAuth) -> SearchResponse:
    """Retrieve relevant documents across authorized departments (no LLM generation)."""
    return await SearchService.search(current_user, data.query, data.top_k)


@router.post("/rag/chat", response_model=ChatResponse, summary="RAG chat with generation")
async def rag_chat(data: ChatRequest, current_user: User = DependAuth) -> ChatResponse:
    """Full RAG pipeline: retrieve context + generate answer with citations."""
    return await SearchService.chat(current_user, data.question, data.top_k)
