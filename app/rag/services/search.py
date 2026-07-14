"""Search and chat service — bridges auth, departments, and RAG runtime."""

from __future__ import annotations

from typing import List

from fastapi import HTTPException

from app.models import Dept, User
from app.rag.schemas.search import ChatResponse, ChatSource, SearchResponse, SearchResult
from app.rag.services.department_scope import DepartmentScopeService
from app.rag.services.rag_runtime import rag_runtime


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
            raise HTTPException(status_code=503, detail="RAG service is not ready")

        dept_names = await cls._department_names(user)
        docs = await rag_runtime.retrieve(
            query,
            department_ids=dept_names if dept_names != ["*"] else None,
            top_k=top_k,
        )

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
            raise HTTPException(status_code=503, detail="RAG service is not ready")

        dept_names = await cls._department_names(user)

        cached = rag_runtime.cache_lookup(question, dept_names if dept_names != ["*"] else None)
        if cached:
            return ChatResponse(answer=cached, sources=[], trace_id="cache-hit")

        try:
            result = await rag_runtime.ask(
                question,
                department_ids=dept_names if dept_names != ["*"] else None,
                user=user.username,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        rag_runtime.cache_store(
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
