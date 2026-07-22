"""RAG search and chat endpoints."""

import json
import logging
import time

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.core.dependency import DependAuth, DependPermission
from app.models import User
from app.rag.schemas.search import ChatRequest, SearchRequest
from app.rag.services.search import SearchService
from app.schemas.base import Success

router = APIRouter(dependencies=[DependPermission], tags=["rag-search"])
logger = logging.getLogger(__name__)


@router.post("/rag/search", summary="Department-scoped knowledge search")
async def search_knowledge(data: SearchRequest, current_user: User = DependAuth):
    """Retrieve relevant documents across authorized departments (no LLM generation)."""
    result = await SearchService.search(current_user, data.query, data.top_k)
    return Success(data=result.model_dump())


@router.post("/rag/chat", summary="RAG chat with generation")
async def rag_chat(data: ChatRequest, current_user: User = DependAuth):
    """Full RAG pipeline: retrieve context + generate answer with citations."""
    result = await SearchService.chat(current_user, data.question, data.top_k)
    return Success(data=result.model_dump())


def _sse(event_type: str, data: dict) -> str:
    """格式化一条 SSE 消息: event 行 + data 行(JSON)。"""
    return f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/rag/chat/stream", summary="RAG chat with streaming generation (SSE)")
async def rag_chat_stream(data: ChatRequest, current_user: User = DependAuth) -> StreamingResponse:
    """流式 RAG 问答(Server-Sent Events)。

    事件序列:
      - event: sources  → 检索到的来源文档数组(立即下发)
      - event: token    → 生成文本块(可多次,逐字流入)
      - event: done     → trace_id / 用量 / 耗时(或缓存命中的整段答案)
      - event: error    → 异常信息
    """
    async def event_source():
        started_at = time.perf_counter()
        event_count = 0
        question_summary = " ".join(data.question.split())[:100]
        logger.info(
            "rag_chat_stream_started user_id=%s username=%s top_k=%s question=%s",
            current_user.id,
            current_user.username,
            data.top_k,
            question_summary,
        )
        try:
            async for event in SearchService.chat_stream(current_user, data.question, data.top_k):
                event_count += 1
                yield _sse(event["type"], event)
        except Exception as exc:  # noqa: BLE001 - SSE 流不能让异常裸抛,转成 error 事件
            logger.exception(
                "rag_chat_stream_failed user_id=%s username=%s events=%s elapsed_ms=%s question=%s",
                current_user.id,
                current_user.username,
                event_count,
                round((time.perf_counter() - started_at) * 1000, 1),
                question_summary,
            )
            yield _sse("error", {"type": "error", "detail": str(exc)[:500]})
        else:
            logger.info(
                "rag_chat_stream_completed user_id=%s username=%s events=%s elapsed_ms=%s question=%s",
                current_user.id,
                current_user.username,
                event_count,
                round((time.perf_counter() - started_at) * 1000, 1),
                question_summary,
            )

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # 禁用 Nginx/Caddy 缓冲,确保 token 实时下发
        },
    )
