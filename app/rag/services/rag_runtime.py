"""
RAG runtime service — manages the lifecycle of all RAG modules.

This is the central coordinator that wires together:
  - DataPreparationModule   (document loading + chunking)
  - IndexConstructionModule (FAISS vector index)
  - RetrievalOptimizationModule (hybrid search, RRF, MMR, RBAC)
  - Reranker                (cross-encoder reranking)
  - GenerationIntegrationModule (LLM generation)
  - CacheService            (answer caching)
  - Tracer                  (observability)

Design:
  - Modules are initialized lazily; failures don't block the application.
  - Management endpoints remain available even when RAG is unavailable.
  - RAG readiness is reported separately from process health.
  - Department-scoped retrieval is enforced by the service layer.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Dict, List, Optional, Sequence

from app.models import RAGQueryLog
from app.models.enums import RAGQueryStatus
from app.rag.modules.config import DEFAULT_CONFIG

logger = logging.getLogger(__name__)


@dataclass
class RAGStatus:
    """Snapshot of RAG subsystem health."""

    ready: bool = False
    embedding_model: Optional[str] = None
    index_loaded: bool = False
    chunk_count: int = 0
    index_path: Optional[str] = None
    errors: List[str] = field(default_factory=list)
    department_count: int = 0


class RAGRuntime:
    """Singleton coordinator for the RAG module lifecycle.

    Usage:
        runtime = RAGRuntime()
        await runtime.initialize()          # optional eager init
        status = runtime.status             # readiness check
        result = await runtime.ask(question, department_ids=[1, 2])
    """

    def __init__(self, config: Any = None):
        self._config = config or DEFAULT_CONFIG
        self._data_prep: Optional[DataPreparationModule] = None
        self._index: Optional[IndexConstructionModule] = None
        self._retrieval: Optional[RetrievalOptimizationModule] = None
        self._reranker: Any = None
        self._generation: Optional[GenerationIntegrationModule] = None
        self._cache: Optional[CacheService] = None
        self._tracer: Optional[Tracer] = None
        self._errors: List[str] = []

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def initialize(self) -> None:
        """Eagerly initialize all RAG modules. Failures are collected, not raised."""
        self._errors.clear()
        _log("=== RAG 初始化开始 ===")

        _log("[1/6] 加载文档处理模块...")
        try:
            self._init_data_prep()
            _log("  ✓ 文档处理模块就绪")
        except Exception as exc:
            msg = f"文档处理模块: {_short_error(exc)}"
            _log("  ✗ %s", msg, level="warning")
            self._errors.append(msg)

        _log("[2/6] 加载嵌入模型 + FAISS 索引...")
        try:
            self._init_index()
            if self._index and self._index.vectorstore:
                _log("  ✓ 索引已加载，向量数: %s", self._index.vectorstore.index.ntotal)
            else:
                _log("  - 索引文件不存在，将在首次构建时创建")
        except Exception as exc:
            msg = f"索引/嵌入模块: {_short_error(exc)}"
            _log("  ✗ %s", msg, level="warning")
            self._errors.append(msg)

        _log("[3/6] 初始化追踪器...")
        try:
            self._init_tracer()
            _log("  ✓ 追踪器就绪")
        except Exception as exc:
            msg = f"追踪模块: {_short_error(exc)}"
            _log("  ✗ %s", msg, level="warning")
            self._errors.append(msg)

        _log("[4/6] 初始化缓存...")
        try:
            self._init_cache()
            _log("  ✓ 缓存就绪")
        except Exception as exc:
            msg = f"缓存模块: {_short_error(exc)}"
            _log("  ✗ %s", msg, level="warning")
            self._errors.append(msg)

        if self._index is not None and self._index.vectorstore is not None:
            _log("[5/6] 构建检索模块（混合检索 + 部门索引）...")
            try:
                self._init_retrieval()
                dept_count = len(self._retrieval.dept_indexes) if self._retrieval and self._retrieval.dept_indexes else 0
                _log("  ✓ 检索模块就绪，部门索引: %s 个", dept_count)
            except Exception as exc:
                msg = f"检索模块: {_short_error(exc)}"
                _log("  ✗ %s", msg, level="warning")
                self._errors.append(msg)
        else:
            _log("[5/6] 跳过检索模块（索引未加载）")

        _log("[6/6] 连接 LLM 生成模块...")
        try:
            self._init_generation()
            _log("  ✓ LLM 生成模块就绪（供应商: %s, 模型: %s）", self._config.llm_provider, self._config.llm_model)
        except Exception as exc:
            msg = f"生成模块: {_short_error(exc)}"
            _log("  ✗ %s", msg, level="warning")
            self._errors.append(msg)

        ok = 6 - len(self._errors)
        _log("=== RAG 初始化完成: %s/6 模块就绪, %s 个错误 ===", ok, len(self._errors))
        if self._errors:
            _log("  错误详情: %s", self._errors, level="warning")

    def _init_data_prep(self) -> None:
        from app.rag.modules.data_preparation import DataPreparationModule
        self._data_prep = DataPreparationModule(
            data_path=self._config.data_path,
            chunk_size=self._config.chunk_size,
            chunk_overlap=self._config.chunk_overlap,
        )

    def _init_index(self) -> None:
        from app.rag.modules.index_construction import IndexConstructionModule
        self._index = IndexConstructionModule(
            model_name=self._config.embedding_model,
            index_save_path=self._config.index_save_path,
        )
        self._index.load_index()

    def _init_retrieval(self) -> None:
        if self._index is None or self._index.vectorstore is None:
            return
        try:
            from app.rag.modules.reranker import Reranker

            self._reranker = Reranker()
        except Exception:
            logger.info("Reranker not available, retrieval will skip rerank step")
            self._reranker = None

        from app.rag.modules.retrieval_optimization import RetrievalOptimizationModule

        chunks = self._data_prep.chunks if self._data_prep else []
        dept_indexes = {}
        if self._index.vectorstore is not None:
            try:
                dept_indexes = self._index.build_department_indexes(self._index.vectorstore)
            except Exception as exc:
                logger.warning("Department indexes unavailable: %s", exc)

        self._retrieval = RetrievalOptimizationModule(
            vectorstore=self._index.vectorstore,
            chunks=chunks,
            reranker=self._reranker,
            config=self._config,
            dept_indexes=dept_indexes,
            index_save_dir=self._config.index_save_path,
        )

    def _init_generation(self) -> None:
        from app.rag.modules.generation_integration import GenerationIntegrationModule
        self._generation = GenerationIntegrationModule(
            llm_provider=self._config.llm_provider,
            llm_base_url=self._config.llm_base_url,
            llm_api_key=self._config.llm_api_key,
            model_name=self._config.llm_model,
            temperature=self._config.temperature,
            max_tokens=self._config.max_tokens,
        )

    def _init_tracer(self) -> None:
        from app.rag.modules.tracer import Tracer
        self._tracer = Tracer()

    def _init_cache(self) -> None:
        from app.rag.modules.cache_service import CacheService
        embeddings = self._index.embeddings if self._index else None
        self._cache = CacheService(embeddings=embeddings)

    # ------------------------------------------------------------------
    # Readiness
    # ------------------------------------------------------------------

    @property
    def is_ready(self) -> bool:
        """RAG is ready when index is loaded and retrieval is available."""
        return (
            self._index is not None
            and self._index.vectorstore is not None
            and self._retrieval is not None
        )

    @property
    def status(self) -> RAGStatus:
        dept_count = 0
        if self._retrieval is not None and self._retrieval.dept_indexes:
            dept_count = len(self._retrieval.dept_indexes)

        return RAGStatus(
            ready=self.is_ready,
            embedding_model=self._config.embedding_model,
            index_loaded=self._index is not None and self._index.vectorstore is not None,
            chunk_count=len(self._data_prep.chunks) if self._data_prep else 0,
            index_path=self._config.index_save_path,
            errors=list(self._errors),
            department_count=dept_count,
        )

    # ------------------------------------------------------------------
    # Retrieval
    # ------------------------------------------------------------------

    async def retrieve(
        self,
        query: str,
        *,
        department_ids: Optional[Sequence[int]] = None,
        top_k: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Department-scoped document retrieval.

        Returns a list of dicts with keys: content, source, score, department.
        """
        if not self.is_ready:
            raise RuntimeError("RAG runtime is not ready")

        k = top_k or self._config.top_k

        if department_ids is not None and self._retrieval is not None:
            results = self._retrieval.permission_aware_search(
                query, department_ids=list(department_ids), k=k
            )
        elif self._retrieval is not None:
            results = self._retrieval.hybrid_search(query, k=k)
        else:
            results = []

        return [
            {
                "content": doc.page_content,
                "source": doc.metadata.get("source", ""),
                "score": doc.metadata.get("score", None),
                "department": doc.metadata.get("department", ""),
            }
            for doc in results
        ]

    # ------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------

    async def ask(
        self,
        question: str,
        *,
        department_ids: Optional[Sequence[int]] = None,
        user: str = "",
    ) -> Dict[str, Any]:
        """Full RAG pipeline: retrieve context + generate answer.

        Returns a dict with: answer, sources, trace_id.
        """
        from app.rag.modules.tracer import time_it, elapsed_ms

        if not self.is_ready:
            raise RuntimeError("RAG runtime is not ready")
        if self._generation is None:
            raise RuntimeError("Generation module is not available")

        trace = None
        if self._tracer:
            trace = self._tracer.start(question, user=user)
            trace_id = trace["trace_id"]
        else:
            trace_id = ""

        try:
            t0 = time_it()
            docs = await self.retrieve(question, department_ids=department_ids)
            if trace is not None:
                self._tracer.step(trace, "retrieve", question[:200], f"{len(docs)} docs", elapsed_ms(t0))

            t0 = time_it()
            answer = await self._generate(question, docs)
            if trace is not None:
                self._tracer.step(trace, "generate", question[:200], answer[:200], elapsed_ms(t0))
                self._tracer.finish(trace, answer, status="ok", provider=self._config.llm_provider)
            # Write compact summary to database
            await self._write_query_log(
                trace_id=trace["trace_id"] if trace else "",
                question=question, user=user, docs=docs,
                trace=trace or {}, status=RAGQueryStatus.SUCCEEDED,
            )
        except Exception as exc:
            if trace is not None:
                self._tracer.finish(trace, "", status="error", error=str(exc)[:500], provider=self._config.llm_provider)
            # Write failure summary to database
            await self._write_query_log(
                trace_id=trace["trace_id"] if trace else "",
                question=question, user=user, docs=[],
                trace=trace or {}, status=RAGQueryStatus.FAILED,
            )
            raise

        return {
            "answer": answer,
            "sources": [
                {"content": d["content"][:300], "source": d["source"], "score": d["score"]}
                for d in docs
            ],
            "trace_id": trace_id,
        }

    async def _generate(self, question: str, docs: List[Dict[str, Any]]) -> str:
        if self._generation is None:
            return ""
        context = "\n\n".join(d["content"] for d in docs)
        result = self._generation.generate_answer(question=question, context=context)
        return str(result)

    # ------------------------------------------------------------------
    # Cache
    # ------------------------------------------------------------------

    def cache_lookup(self, question: str, department_ids: Optional[Sequence[int]] = None) -> Optional[str]:
        if self._cache is None:
            return None
        perm_sig = _department_signature(department_ids)
        return self._cache.lookup(question, perm_sig=perm_sig)

    def cache_store(
        self,
        question: str,
        answer: str,
        department_ids: Optional[Sequence[int]] = None,
    ) -> None:
        if self._cache is None:
            return
        perm_sig = _department_signature(department_ids)
        self._cache.store(question, answer, perm_sig=perm_sig)

    # ------------------------------------------------------------------
    # Index management
    # ------------------------------------------------------------------

    async def build_index(self, force: bool = False) -> Dict[str, Any]:
        """Build or rebuild the FAISS index from source documents.

        Returns index build statistics.
        """
        if self._data_prep is None:
            raise RuntimeError("Data preparation module is not available")
        if self._index is None:
            raise RuntimeError("Index module is not available")

        self._data_prep.load_documents()
        chunks = self._data_prep.chunk_documents()

        if force or self._index.vectorstore is None:
            self._index.build_vector_index(chunks)
        else:
            self._index.build_incremental(chunks)

        self._index.save_index()
        stats = self._data_prep.get_statistics()
        self._init_retrieval()

        return {
            "chunks": stats.get("total_chunks", 0),
            "documents": stats.get("total_documents", 0),
            "departments": stats.get("departments", {}),
            "avg_chunk_size": stats.get("avg_chunk_size", 0),
        }

    def index_info(self) -> Dict[str, Any]:
        if self._index is None:
            return {"loaded": False}
        return {
            "loaded": self._index.vectorstore is not None,
            "path": self._config.index_save_path,
            "embedding_model": self._config.embedding_model,
            "chunk_count": len(self._data_prep.chunks) if self._data_prep else 0,
        }

    @staticmethod
    async def _write_query_log(
        *,
        trace_id: str,
        question: str,
        user: str,
        docs: List[Dict[str, Any]],
        trace: Dict[str, Any],
        status: RAGQueryStatus,
    ) -> None:
        """Write full trace record via raw SQL (avoids FK object requirement)."""
        import json as _json
        from tortoise import Tortoise

        try:
            detail = {
                "steps": trace.get("steps", []),
                "answer": trace.get("answer", ""),
                "error": trace.get("error"),
                "ts": trace.get("ts", ""),
                "user": user,
            }
            detail_str = _json.dumps(detail, ensure_ascii=False)
            conn = Tortoise.get_connection("sqlite")
            await conn.execute_query(
                """INSERT INTO rag_query_log
                   (user_id, trace_id, question_hash, question_summary, duration_ms,
                    input_tokens, output_tokens, estimated_cost, source_hit_count,
                    status, detail_json, created_at)
                   VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [trace_id,
                 hashlib.md5(question.encode()).hexdigest()[:16],
                 question[:256],
                 trace.get("total_ms", 0),
                 trace.get("tokens", {}).get("prompt", 0),
                 trace.get("tokens", {}).get("completion", 0),
                 str(trace.get("cost_usd", 0.0)),
                 len(docs),
                 status.value,
                 detail_str,
                 datetime.now(UTC).isoformat(),
                 ],
            )
        except Exception:
            logger.warning("Failed to write query log to database", exc_info=True)


def _log(fmt: str, *args, level: str = "info") -> None:
    """Output to both stdout and logger for visibility in background tasks."""
    msg = fmt % args if args else fmt
    # Print for terminal visibility (background tasks often bypass logger handlers)
    prefix = "RAG  " if level == "info" else "RAG⚠ "
    print(f"{prefix}{msg}", flush=True)
    # Also write to logger for file persistence
    log_func = logger.warning if level == "warning" else logger.info
    log_func(msg)


def _short_error(exc: Exception) -> str:
    """Return a user-friendly one-line error message."""
    msg = str(exc).split("\n")[0]  # first line only
    # Translate common cryptic errors
    if "extra_items" in msg:
        return "需要 Python 3.13+，请运行: uv python install 3.13 && uv sync"
    return msg[:200]


def _department_signature(department_ids: Optional[Sequence[int]]) -> str:
    if not department_ids:
        return "all"
    return ",".join(str(d) for d in sorted(department_ids))


# Module-level singleton — initialized during app startup.
rag_runtime = RAGRuntime()
