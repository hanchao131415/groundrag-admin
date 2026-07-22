"""Search and chat service — bridges auth, departments, and RAG runtime."""

from __future__ import annotations

import inspect
from typing import Any, AsyncIterator, Dict, List

from fastapi import HTTPException

from app.models import Dept, User
from app.rag.schemas.search import ChatResponse, ChatSource, SearchResponse, SearchResult
from app.rag.services.department_scope import DepartmentScopeService
from app.rag.services.execution import RAGBusyError, RAGBuildInProgressError
from app.rag.services.rag_runtime import rag_runtime


def _service_unavailable(detail: str) -> HTTPException:
    """Create a stable RAG service error without exposing internal exception text."""
    return HTTPException(status_code=503, detail=detail)


class SearchService:
    @staticmethod
    async def _department_names(user: User) -> List[str]:
        """Resolve user's department names for the retrieval module.

        The RAG modules use department *names* (strings), not IDs.
        Superusers get '*' for unrestricted access.
        """
        if user.is_superuser:
            return ["*"]

        scope = await DepartmentScopeService.for_user(user)
        if not scope.department_ids:
            return []

        names = await Dept.filter(
            id__in=scope.department_ids, is_deleted=False
        ).values_list("name", flat=True)
        return list(names)

    @classmethod
    async def search(cls, user: User, query: str, top_k: int = 5) -> SearchResponse:
        """Department-scoped knowledge search (retrieval only, no LLM)."""
        if not rag_runtime.is_ready:
            raise _service_unavailable("RAG_NOT_READY")

        dept_names = await cls._department_names(user)
        try:
            docs = await rag_runtime.retrieve(
                query,
                department_ids=dept_names if dept_names != ["*"] else None,
                top_k=top_k,
            )
        except RAGBusyError:
            raise HTTPException(status_code=503, detail="RAG_QUERY_BUSY")

        results = [
            SearchResult(
                content=doc.get("content", ""),
                source=doc.get("source", ""),
                score=doc.get("score"),
                department=doc.get("department", ""),
            )
            for doc in docs
        ]
        return SearchResponse(query=query, results=results, total=len(results))

    @classmethod
    async def chat(cls, user: User, question: str, top_k: int = 3) -> ChatResponse:
        """Full RAG pipeline: retrieve + generate answer."""
        if not rag_runtime.is_ready:
            raise _service_unavailable("RAG_NOT_READY")

        dept_names = await cls._department_names(user)

        cached = await rag_runtime.cache_lookup(question, dept_names if dept_names != ["*"] else None)
        if cached:
            return ChatResponse(answer=cached, sources=[], trace_id="cache-hit")

        try:
            kwargs = {
                "department_ids": dept_names if dept_names != ["*"] else None,
                "user": user.username,
            }
            if "user_id" in inspect.signature(rag_runtime.ask).parameters:
                kwargs["user_id"] = user.id
            result = await rag_runtime.ask(question, **kwargs)
        except RAGBusyError:
            raise HTTPException(status_code=503, detail="RAG_QUERY_BUSY")
        except RAGBuildInProgressError:
            raise HTTPException(status_code=409, detail="RAG_BUILD_IN_PROGRESS")
        except RuntimeError as exc:
            raise _service_unavailable(f"RAG_NOT_READY: {exc}") from exc

        await rag_runtime.cache_store(
            question, result["answer"],
            dept_names if dept_names != ["*"] else None,
        )

        sources = [
            ChatSource(content=s["content"], source=s["source"], score=s["score"])
            for s in result.get("sources", [])
        ]
        return ChatResponse(
            answer=result.get("answer", ""),
            sources=sources,
            trace_id=result.get("trace_id", ""),
        )

    @classmethod
    async def chat_stream(
        cls, user: User, question: str, top_k: int = 3
    ) -> AsyncIterator[Dict[str, Any]]:
        """流式 RAG 管线(SSE 用)。

        缓存命中:下发一个 done 事件(整段答案),标注 cache-hit。
        未命中:透传 rag_runtime.ask_stream 的事件流,并在结束后写回缓存。
        """
        if not rag_runtime.is_ready:
            raise _service_unavailable("RAG_NOT_READY")

        dept_names = await cls._department_names(user)
        dept_arg = dept_names if dept_names != ["*"] else None

        cached = await rag_runtime.cache_lookup(question, dept_arg)
        if cached:
            yield {
                "type": "done",
                "answer": cached,
                "trace_id": "cache-hit",
                "cached": True,
            }
            return

        full_answer: List[str] = []
        async for event in rag_runtime.ask_stream(
            question, department_ids=dept_arg, user_id=user.id, user=user.username
        ):
            if event["type"] == "token":
                full_answer.append(event["text"])
            yield event

        # 写回缓存(只在正常结束时)
        if full_answer:
            await rag_runtime.cache_store(question, "".join(full_answer), dept_arg)
