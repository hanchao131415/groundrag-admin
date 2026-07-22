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

import asyncio
import hashlib
import logging
import os
import shutil
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, AsyncIterator, Dict, List, Optional, Sequence

from app.models.enums import RAGQueryStatus
from app.rag.modules.config import DEFAULT_CONFIG

if TYPE_CHECKING:
    # 仅用于类型注解(配合 from __future__ import annotations,运行时不导入,
    # 避免在 aerich 迁移等无 ML 依赖场景下强制加载 faiss/torch)
    from app.rag.modules.cache_service import CacheService
    from app.rag.modules.data_preparation import DataPreparationModule
    from app.rag.modules.generation_integration import GenerationIntegrationModule
    from app.rag.modules.index_construction import IndexConstructionModule
    from app.rag.modules.retrieval_optimization import RetrievalOptimizationModule
    from app.rag.modules.tracer import Tracer

logger = logging.getLogger(__name__)


@dataclass
class BuildStatus:
    """Track the state of an in-progress or completed index build."""

    state: str = "idle"  # idle | building | succeeded | failed
    build_id: str = ""
    stage: str = ""
    started_at: str = ""
    last_success_at: str = ""
    last_error: str = ""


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
    # Versioned index
    index_version: str = ""
    build_state: str = "idle"
    build_stage: str = ""
    last_success_at: str = ""
    last_error: str = ""
    phase: str = "idle"
    phase_started_at: str = ""
    phase_durations_ms: Dict[str, float] = field(default_factory=dict)
    warmup_started_at: str = ""
    warmup_finished_at: str = ""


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
        from app.rag.services.execution import RAGExecution

        self._execution = RAGExecution(
            query_workers=self._config.query_workers,
            query_limit=self._config.query_concurrency,
            acquire_timeout=self._config.query_acquire_timeout,
        )
        self._build_status = BuildStatus()
        self._snapshot: Any = None
        self._initialize_task: Optional[asyncio.Task] = None
        self._phase = "idle"
        self._phase_started_at = ""
        self._phase_durations_ms: Dict[str, float] = {}
        self._warmup_started_at = ""
        self._warmup_finished_at = ""

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def initialize(self) -> None:
        """Run one shared warmup task without blocking the event loop."""
        if self._initialize_task is None or self._initialize_task.done():
            self._warmup_started_at = datetime.now(UTC).isoformat()
            self._set_phase("initializing")
            self._initialize_task = asyncio.create_task(asyncio.to_thread(self._initialize_sync))
        try:
            await self._initialize_task
        finally:
            if not self._warmup_finished_at:
                self._set_phase("ready" if self.is_ready else "degraded")
                self._warmup_finished_at = datetime.now(UTC).isoformat()

    def _initialize_sync(self) -> None:
        """Eagerly initialize all RAG modules. Failures are collected, not raised."""
        self._errors.clear()
        _log("=== RAG 初始化开始 ===")

        _log("[1/6] 加载文档处理模块...")
        try:
            self._init_data_prep()
            _log("  [OK] 文档处理模块就绪")
        except Exception as exc:
            msg = f"文档处理模块: {_short_error(exc)}"
            _log("  [ERROR] %s", msg, level="warning")
            self._errors.append(msg)

        _log("[2/6] 加载嵌入模型 + FAISS 索引...")
        try:
            self._init_index()
            if self._index and self._index.vectorstore:
                _log("  [OK] 索引已加载，向量数: %s", self._index.vectorstore.index.ntotal)
            else:
                _log("  - 索引文件不存在，将在首次构建时创建")
        except Exception as exc:
            msg = f"索引/嵌入模块: {_short_error(exc)}"
            _log("  [ERROR] %s", msg, level="warning")
            self._errors.append(msg)

        _log("[3/6] 初始化追踪器...")
        try:
            self._init_tracer()
            _log("  [OK] 追踪器就绪")
        except Exception as exc:
            msg = f"追踪模块: {_short_error(exc)}"
            _log("  [ERROR] %s", msg, level="warning")
            self._errors.append(msg)

        _log("[4/6] 初始化缓存...")
        try:
            self._init_cache()
            _log("  [OK] 缓存就绪")
        except Exception as exc:
            msg = f"缓存模块: {_short_error(exc)}"
            _log("  [ERROR] %s", msg, level="warning")
            self._errors.append(msg)

        if self._index is not None and self._index.vectorstore is not None:
            _log("[5/6] 构建检索模块（混合检索 + 部门索引）...")
            try:
                self._init_retrieval()
                dept_count = len(self._retrieval.dept_indexes) if self._retrieval and self._retrieval.dept_indexes else 0
                _log("  [OK] 检索模块就绪，部门索引: %s 个", dept_count)
            except Exception as exc:
                msg = f"检索模块: {_short_error(exc)}"
                _log("  [ERROR] %s", msg, level="warning")
                self._errors.append(msg)
        else:
            _log("[5/6] 跳过检索模块（索引未加载）")

        _log("[6/6] 连接 LLM 生成模块...")
        try:
            self._init_generation()
            _log("  [OK] LLM 生成模块就绪（供应商: %s, 模型: %s）", self._config.llm_provider, self._config.llm_model)
        except Exception as exc:
            msg = f"生成模块: {_short_error(exc)}"
            _log("  [ERROR] %s", msg, level="warning")
            self._errors.append(msg)

        self._set_phase("ready" if self.is_ready else "degraded")
        self._warmup_finished_at = datetime.now(UTC).isoformat()
        ok = 6 - len(self._errors)
        _log("=== RAG 初始化完成: %s/6 模块就绪, %s 个错误 ===", ok, len(self._errors))
        if self._errors:
            _log("  错误详情: %s", self._errors, level="warning")

    def _set_phase(self, phase: str) -> None:
        now = datetime.now(UTC)
        if self._phase_started_at:
            started = datetime.fromisoformat(self._phase_started_at)
            self._phase_durations_ms[self._phase] = (now - started).total_seconds() * 1000
        self._phase = phase
        self._phase_started_at = now.isoformat()

    def _init_data_prep(self) -> None:
        from app.rag.modules.data_preparation import DataPreparationModule
        self._data_prep = DataPreparationModule(
            data_path=self._config.data_path,
            chunk_size=self._config.chunk_size,
            chunk_overlap=self._config.chunk_overlap,
        )

    def _init_index(self) -> None:
        from app.rag.modules.index_construction import IndexConstructionModule
        from app.rag.services.snapshot import resolve_current_version

        index_root = Path(self._config.index_save_path)
        try:
            load_path = resolve_current_version(index_root)
        except FileNotFoundError:
            # 兼容版本化发布机制引入前直接保存在根目录的旧索引。
            load_path = index_root

        self._index = IndexConstructionModule(
            model_name=self._config.embedding_model,
            index_save_path=str(load_path),
            cache_folder=self._config.model_cache_dir,
        )
        self._index.load_index()

    def _init_retrieval(self) -> None:
        if self._index is None or self._index.vectorstore is None:
            return
        try:
            from app.rag.modules.reranker import Reranker

            self._reranker = Reranker(cache_dir=self._config.model_cache_dir)
        except Exception:
            logger.warning("Reranker not available, retrieval will skip rerank step", exc_info=True)
            self._reranker = None

        chunks = self._data_prep.chunks if self._data_prep else []
        if not chunks:
            chunks = _restore_chunks_from_vectorstore(self._index.vectorstore)
            if self._data_prep is not None:
                self._data_prep.chunks = chunks
        dept_indexes = {}
        if self._index.vectorstore is not None:
            try:
                dept_indexes = self._index.build_department_indexes(self._index.vectorstore)
            except Exception as exc:
                logger.warning("Department indexes unavailable: %s", exc)

        self._retrieval = self._create_retrieval(
            self._index.vectorstore, chunks, dept_indexes, self._config.index_save_path
        )
        manifest = self._load_published_manifest()
        version = manifest.build_id if manifest is not None else "legacy"
        if manifest is not None:
            self._build_status = BuildStatus(
                state="succeeded",
                build_id=manifest.build_id,
                last_success_at=manifest.created_at,
            )
        self._snapshot = self._make_snapshot(version, manifest=manifest)

    def _create_retrieval(self, vectorstore, chunks, dept_indexes, index_save_dir):
        """Create an isolated retrieval graph for one index version."""
        from app.rag.modules.retrieval_optimization import RetrievalOptimizationModule

        return RetrievalOptimizationModule(
            vectorstore=vectorstore,
            chunks=chunks,
            reranker=self._reranker,
            config=self._config,
            dept_indexes=dept_indexes,
            index_save_dir=index_save_dir,
        )

    def _make_snapshot(self, version: str, manifest: Any = None):
        """Freeze the currently initialized retrieval graph into one query snapshot."""
        from app.rag.services.snapshot import RAGSnapshot

        retrieval = self._retrieval
        return RAGSnapshot(
            version=version,
            manifest=manifest,
            vectorstore=self._index.vectorstore if self._index else None,
            bm25_retriever=getattr(retrieval, "bm25_retriever", None),
            department_vectorstores=getattr(retrieval, "dept_indexes", {}) or {},
            department_bm25=getattr(retrieval, "department_bm25", {}) or {},
            chunks=tuple(self._data_prep.chunks if self._data_prep else ()),
            reranker=self._reranker,
            retrieval=retrieval,
        )

    def _load_published_manifest(self):
        """从 CURRENT 指针恢复已发布清单；损坏时降级为缺失状态。"""
        from app.rag.services.index_manifest import IndexManifest

        index_root = Path(self._config.index_save_path)
        current = index_root / "CURRENT"
        if not current.is_file():
            return None
        try:
            build_id = current.read_text(encoding="utf-8").strip()
            if not build_id:
                return None
            return IndexManifest.load_and_validate(index_root / "versions" / build_id)
        except Exception as exc:
            logger.warning("Published RAG manifest unavailable: %s", exc)
            return None

    def capture_snapshot(self):
        """Capture the immutable reference used for the entire query."""
        snapshot = self._snapshot
        if snapshot is None:
            raise RuntimeError("RAG runtime is not ready")
        return snapshot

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
        from app.rag.services.cache_backend import LocalCacheBackend

        self._cache = LocalCacheBackend(
            cache_dir=self._config.cache_dir,
            max_entries=self._config.cache_max_entries,
            ttl_seconds=self._config.cache_ttl_seconds,
            size_limit=self._config.disk_cache_size_mb * 1024 * 1024,
        )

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

        bs = self._build_status
        return RAGStatus(
            ready=self.is_ready,
            embedding_model=self._config.embedding_model,
            index_loaded=self._index is not None and self._index.vectorstore is not None,
            chunk_count=len(self._data_prep.chunks) if self._data_prep else 0,
            index_path=self._config.index_save_path,
            errors=list(self._errors),
            department_count=dept_count,
            index_version=bs.build_id if bs.state in ("succeeded", "building") else "",
            build_state=bs.state,
            build_stage=bs.stage,
            last_success_at=bs.last_success_at,
            last_error=bs.last_error,
            phase=self._phase,
            phase_started_at=self._phase_started_at,
            phase_durations_ms=dict(self._phase_durations_ms),
            warmup_started_at=self._warmup_started_at,
            warmup_finished_at=self._warmup_finished_at,
        )

    async def status_with_freshness(self) -> Dict[str, Any]:
        """Return readiness plus persistent document/index freshness metadata."""
        from app.rag.services.index_freshness import IndexFreshnessEvaluator

        payload = asdict(self.status)
        manifest = getattr(self._snapshot, "manifest", None)
        pending = 0
        latest_change = ""
        check_failed = False
        try:
            if manifest is not None:
                pending, latest_change = await self._document_change_summary(manifest.created_at)
        except Exception as exc:
            check_failed = True
            logger.warning("Unable to evaluate RAG index freshness: %s", exc)

        freshness = IndexFreshnessEvaluator.evaluate(
            manifest=manifest,
            pending_document_changes=pending,
            current_config_hash=_compute_config_hash(self._config),
            build_state=self._build_status.state,
            check_failed=check_failed,
        )
        payload.update(asdict(freshness))
        payload["freshness_reasons"] = list(freshness.freshness_reasons)
        payload["pending_document_changes"] = pending
        payload["latest_document_change_at"] = latest_change
        payload["last_indexed_at"] = getattr(manifest, "created_at", "") or ""
        return payload

    async def _document_change_summary(self, indexed_at: str) -> tuple[int, str]:
        from app.models import KnowledgeDocument

        changed = KnowledgeDocument.filter(updated_at__gt=indexed_at)
        pending = await changed.count()
        latest = await changed.order_by("-updated_at").first()
        latest_change = latest.updated_at.isoformat() if latest and latest.updated_at else ""
        return pending, latest_change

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

        # 注意:这里的 department_ids 实际是部门名字符串列表(引擎用名字而非 ID)。
        # 超管传 None 表示全库检索;普通用户传 ["IT部","公共"] 等。
        dept_list = list(department_ids) if department_ids is not None else None
        query_summary = _bounded_log_text(query, 100)
        department_summary = ",".join(_bounded_log_text(item, 40) for item in (dept_list or ())) or "*"
        started_at = time.perf_counter()
        logger.info(
            "rag_retrieval_started query=%s top_k=%d departments=%s",
            query_summary,
            k,
            department_summary,
        )
        snapshot = self.capture_snapshot()
        candidates = await self._execution.run_query(
            self._retrieve_sync, snapshot, query, dept_list, k
        )

        sources = ",".join(
            f"{_bounded_log_text(candidate.document.metadata.get('source', ''), 80)}@"
            f"{_bounded_log_text(candidate.document.metadata.get('department', ''), 40)}"
            for candidate in candidates[:5]
        ) or "-"
        logger.info(
            "rag_retrieval_completed results=%d elapsed_ms=%.1f sources=%s",
            len(candidates),
            (time.perf_counter() - started_at) * 1000,
            sources,
        )

        return [
            {
                "content": c.document.page_content,
                "source": c.document.metadata.get("source", ""),
                "score": c.rerank_score or c.vector_score,
                "department": c.document.metadata.get("department", ""),
            }
            for c in candidates
        ]

    def _retrieve_sync(
        self,
        snapshot: Any,
        query: str,
        department_ids: Optional[List[str]],
        top_k: int,
    ) -> list:
        """Pure sync retrieval — runs inside the query executor thread pool.

        Uses candidate-based methods so scores live on RetrievalCandidate,
        not on shared Document.metadata.
        """
        retrieval = snapshot.retrieval
        if department_ids is not None and retrieval is not None:
            return retrieval.permission_aware_search_candidates(
                query, user_departments=department_ids, top_k=top_k
            )
        if retrieval is not None:
            return retrieval._hybrid_search_candidates(query, top_k=top_k)
        return []

    # ------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------

    async def ask(
        self,
        question: str,
        *,
        department_ids: Optional[Sequence[int]] = None,
        user_id: int = 0,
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
                trace["sources"] = _trace_sources(docs)
                self._tracer.step(trace, "retrieve", question[:200], f"{len(docs)} docs", elapsed_ms(t0))

            t0 = time_it()
            answer = await self._generate(question, docs)
            if trace is not None:
                self._tracer.step(trace, "generate", question[:200], answer[:200], elapsed_ms(t0))
                self._tracer.finish(trace, answer, status="ok", provider=self._config.llm_provider)
            # Write compact summary to database
            await self._write_query_log(
                trace_id=trace["trace_id"] if trace else "",
                question=question, user_id=user_id, user=user, docs=docs,
                trace=trace or {}, status=RAGQueryStatus.SUCCEEDED,
            )
        except Exception as exc:
            if trace is not None:
                self._tracer.finish(trace, "", status="error", error=str(exc)[:500], provider=self._config.llm_provider)
            # Write failure summary to database
            await self._write_query_log(
                trace_id=trace["trace_id"] if trace else "",
                question=question, user_id=user_id, user=user, docs=[],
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

    async def ask_stream(
        self,
        question: str,
        *,
        department_ids: Optional[Sequence[int]] = None,
        user_id: int = 0,
        user: str = "",
    ) -> AsyncIterator[Dict[str, Any]]:
        """流式 RAG 管线,以事件流形式产出(供 SSE 端点消费)。

        事件序列:
          1. {"type": "sources", "sources": [...]}   检索完成,立即下发来源
          2. {"type": "token", "text": "..."}         逐块生成文本(可多次)
          3. {"type": "done", "trace_id", "usage", "duration_ms"}  收尾

        相比 ask(),把生成阶段拆成 token 流,前端可逐字渲染;检索与生成
        的耗时、用量仍在 done 事件里汇总,并写入 query_log。

        同步生成器 generate_answer_stream_with_usage(基于 chain.stream)
        在线程内跑,token 经 asyncio.Queue 桥接到事件循环,避免阻塞。
        """
        from app.rag.modules.tracer import time_it, elapsed_ms
        from langchain_core.documents import Document as LCDocument

        if not self.is_ready:
            yield {"type": "error", "detail": "RAG runtime is not ready"}
            return
        if self._generation is None:
            yield {"type": "error", "detail": "Generation module is not available"}
            return

        # tracer 启动
        trace = None
        if self._tracer:
            trace = self._tracer.start(question, user=user)
            trace_id = trace["trace_id"]
        else:
            trace_id = ""

        full_answer: List[str] = []
        usage: Optional[Dict[str, int]] = None
        t_retrieve = t_generate = 0.0
        status = RAGQueryStatus.SUCCEEDED
        docs: List[Dict[str, Any]] = []

        try:
            # ---- 阶段 1:检索 ----
            t0 = time_it()
            docs = await self.retrieve(question, department_ids=department_ids)
            t_retrieve = elapsed_ms(t0)
            if trace is not None:
                trace["sources"] = _trace_sources(docs)
                self._tracer.step(trace, "retrieve", question[:200], f"{len(docs)} docs", t_retrieve)

            sources = [
                {
                    "content": d["content"][:300],
                    "source": d["source"],
                    "score": d["score"],
                    "department": d.get("department", ""),
                }
                for d in docs
            ]
            yield {"type": "sources", "sources": sources}

            # ---- 阶段 2:流式生成 ----
            # generate_answer_stream_with_usage 是同步生成器,放线程里跑,
            # 用有界 asyncio.Queue + threading.Event 桥接到事件循环,
            # 实现背压和取消传播。
            context_docs = [
                LCDocument(page_content=d["content"], metadata={"source": d["source"]})
                for d in docs
            ]
            t0 = time_it()
            q: asyncio.Queue = asyncio.Queue(maxsize=self._config.sse_queue_size)
            loop = asyncio.get_running_loop()
            cancel_evt = threading.Event()

            def _run_sync_stream():
                try:
                    for text, u in self._generation.generate_answer_stream_with_usage(question, context_docs):
                        if cancel_evt.is_set():
                            break
                        fut = asyncio.run_coroutine_threadsafe(q.put(("data", text, u)), loop)
                        fut.result()  # block producer if queue is full (backpressure)
                        if cancel_evt.is_set():
                            break
                except Exception as exc:  # noqa: BLE001 - 透传到主协程
                    asyncio.run_coroutine_threadsafe(q.put(("error", str(exc), None)), loop)
                finally:
                    asyncio.run_coroutine_threadsafe(q.put(("end", None, None)), loop)

            executor_future = loop.run_in_executor(None, _run_sync_stream)

            try:
                while True:
                    kind, text, u = await q.get()
                    if kind == "end":
                        break
                    if kind == "error":
                        raise RuntimeError(text)
                    if text:
                        full_answer.append(text)
                        yield {"type": "token", "text": text}
                    if u is not None:
                        usage = u
            finally:
                # 客户端断开或异常时,通知生产者停止投递
                cancel_evt.set()
                # 等待 executor future 收尾(不能中断的 SDK 调用允许收尾)
                try:
                    await asyncio.wrap_future(executor_future)
                except Exception:
                    pass

            t_generate = elapsed_ms(t0)

            answer = "".join(full_answer)
            if trace is not None:
                self._tracer.step(trace, "generate", question[:200], answer[:200], t_generate)
                self._tracer.finish(trace, answer, status="ok", provider=self._config.llm_provider)

        except Exception as exc:
            status = RAGQueryStatus.FAILED
            if trace is not None:
                self._tracer.finish(trace, "", status="error", error=str(exc)[:500], provider=self._config.llm_provider)
            await self._write_query_log(
                trace_id=trace["trace_id"] if trace else "",
                question=question, user_id=user_id, user=user, docs=[],
                trace=trace or {}, status=RAGQueryStatus.FAILED,
            )
            yield {"type": "error", "detail": str(exc)[:500]}
            return

        # ---- 阶段 3:写日志 + done ----
        await self._write_query_log(
            trace_id=trace["trace_id"] if trace else "",
            question=question, user_id=user_id, user=user, docs=docs,
            trace=trace or {}, status=status,
        )
        yield {
            "type": "done",
            "trace_id": trace_id,
            "usage": usage,
            "duration_ms": {"retrieve": round(t_retrieve, 1), "generate": round(t_generate, 1)},
        }

    async def _generate(self, question: str, docs: List[Dict[str, Any]]) -> str:
        if self._generation is None:
            return ""
        context = "\n\n".join(d["content"] for d in docs)
        return await self._execution.run_query(
            self._generate_sync, question, context
        )

    def _generate_sync(self, question: str, context: str) -> str:
        """Pure sync generation — runs inside the query executor thread pool."""
        if self._generation is None:
            return ""
        return str(self._generation.generate_answer(question=question, context=context))

    # ------------------------------------------------------------------
    # Cache
    # ------------------------------------------------------------------

    async def cache_lookup(self, question: str, department_ids: Optional[Sequence[str]] = None) -> Optional[str]:
        """Async cache lookup with permission- and version-isolated key."""
        if self._cache is None:
            return None
        from app.rag.services.cache_backend import CacheKey

        key = CacheKey(
            query=question,
            permission_signature=_department_signature(department_ids),
            index_version=self._build_status.build_id or "legacy",
            generation_config_hash=_compute_config_hash(self._config),
        )
        return await self._cache.get(key)

    async def cache_store(
        self,
        question: str,
        answer: str,
        department_ids: Optional[Sequence[str]] = None,
    ) -> None:
        """Async cache store with permission- and version-isolated key."""
        if self._cache is None:
            return
        from app.rag.services.cache_backend import CacheKey

        key = CacheKey(
            query=question,
            permission_signature=_department_signature(department_ids),
            index_version=self._build_status.build_id or "legacy",
            generation_config_hash=_compute_config_hash(self._config),
        )
        await self._cache.put(key, answer)

    # ------------------------------------------------------------------
    # Index management
    # ------------------------------------------------------------------

    async def build_index(self, force: bool = False) -> Dict[str, Any]:
        """Build or rebuild the FAISS index from source documents.

        Acquires the single-writer build lock, builds in a temporary
        directory, atomically publishes via version directory + CURRENT
        pointer, and swaps the runtime snapshot on success.
        """
        import uuid
        from pathlib import Path

        from app.rag.services.index_manifest import IndexManifest

        if self._data_prep is None:
            raise RuntimeError("Data preparation module is not available")
        if self._index is None:
            raise RuntimeError("Index module is not available")

        build_id = uuid.uuid4().hex[:12]
        index_root = Path(self._config.index_save_path)
        versions_dir = index_root / "versions"
        tmp_dir = index_root / f".build-{build_id}"

        async with await self._execution.try_build():
            self._build_status = BuildStatus(
                state="building", build_id=build_id, stage="loading",
                started_at=datetime.now(UTC).isoformat(),
            )
            try:
                # Stage: load + chunk
                self._build_status.stage = "chunking"
                self._data_prep.load_documents()
                chunks = self._data_prep.chunk_documents()

                # Stage: build index
                self._build_status.stage = "embedding"
                tmp_dir.mkdir(parents=True, exist_ok=True)

                # IndexFlatIP cannot delete individual vectors safely, so each
                # published version is built from the complete corpus.
                new_vectorstore = self._index.build_vector_index(chunks, assign=False)
                self._index.save_index(tmp_dir, new_vectorstore)

                # Stage: build department indexes
                self._build_status.stage = "dept_index"
                dept_indexes = self._index.build_department_indexes(new_vectorstore)
                new_retrieval = self._create_retrieval(new_vectorstore, chunks, dept_indexes, str(tmp_dir))

                # Stage: write manifest + publish
                self._build_status.stage = "publishing"
                stats = self._data_prep.get_statistics()
                artifact_paths = list(tmp_dir.glob("*"))
                corpus_hash = _compute_corpus_hash(chunks)
                config_hash = _compute_config_hash(self._config)

                manifest = IndexManifest.create(
                    build_id=build_id,
                    artifacts=artifact_paths,
                    corpus_hash=corpus_hash,
                    config_hash=config_hash,
                    embedding_model=self._config.embedding_model,
                    vector_dimension=_vector_dimension(new_vectorstore),
                    document_count=stats.get("total_documents", 0),
                    chunk_count=len(chunks),
                    departments=dict(stats.get("departments", {})),
                )
                manifest.write(tmp_dir)

                # Validate manifest before publishing
                IndexManifest.load_and_validate(tmp_dir)

                from app.rag.services.snapshot import RAGSnapshot

                new_snapshot = RAGSnapshot(
                    version=build_id,
                    manifest=manifest,
                    vectorstore=new_vectorstore,
                    bm25_retriever=getattr(new_retrieval, "bm25_retriever", None),
                    department_vectorstores=dept_indexes,
                    department_bm25=getattr(new_retrieval, "department_bm25", {}) or {},
                    chunks=tuple(chunks),
                    reranker=self._reranker,
                    retrieval=new_retrieval,
                )

                # Atomic publish: rename tmp → versions/<build_id>
                versions_dir.mkdir(parents=True, exist_ok=True)
                target_dir = versions_dir / build_id
                tmp_dir.rename(target_dir)

                # Atomically update CURRENT pointer
                current_tmp = index_root / ".CURRENT.tmp"
                current_target = index_root / "CURRENT"
                current_tmp.write_text(build_id, encoding="utf-8")
                os.replace(current_tmp, current_target)

                # One reference assignment publishes the complete query graph.
                self._snapshot = new_snapshot
                self._index.vectorstore = new_vectorstore
                self._retrieval = new_retrieval

                self._build_status = BuildStatus(
                    state="succeeded", build_id=build_id,
                    last_success_at=datetime.now(UTC).isoformat(),
                )
                logger.info("Build %s published successfully", build_id)

            except Exception as exc:
                self._build_status = BuildStatus(
                    state="failed", build_id=build_id,
                    last_error=_short_error(exc),
                )
                # Clean up temporary directory
                if tmp_dir.exists():
                    shutil.rmtree(tmp_dir, ignore_errors=True)
                raise

        return {
            "build_id": build_id,
            "chunks": len(chunks),
            "documents": stats.get("total_documents", 0),
            "departments": stats.get("departments", {}),
            "avg_chunk_size": stats.get("avg_chunk_size", 0),
        }

    def index_info(self) -> Dict[str, Any]:
        if self._index is None:
            return {"loaded": False}
        bs = self._build_status
        return {
            "loaded": self._index.vectorstore is not None,
            "path": self._config.index_save_path,
            "embedding_model": self._config.embedding_model,
            "chunk_count": len(self._data_prep.chunks) if self._data_prep else 0,
            "index_version": bs.build_id if bs.state == "succeeded" else "",
            "build_state": bs.state,
            "last_success_at": bs.last_success_at,
            "last_error": bs.last_error,
        }

    @staticmethod
    async def _write_query_log(
        *,
        trace_id: str,
        question: str,
        user_id: int,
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
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [user_id,
                 trace_id,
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
    # Logger is the single output path for background lifecycle messages.
    # Also write to logger for file persistence
    log_func = logger.warning if level == "warning" else logger.info
    log_func(msg)


def _short_error(exc: Exception) -> str:
    """Return a user-friendly one-line error message."""
    msg = str(exc).split("\n")[0]  # first line only
    # Translate common cryptic errors
    if "extra_items" in msg:
        return "依赖版本不匹配,请运行: uv sync --extra rag 重新安装 RAG 依赖"
    return msg[:200]


def _department_signature(department_ids: Optional[Sequence[int]]) -> str:
    if not department_ids:
        return "all"
    return ",".join(str(d) for d in sorted(department_ids))


def _bounded_log_text(value: Any, limit: int) -> str:
    """压缩并截断日志字段,避免多行内容或超长输入污染控制台。"""
    return " ".join(str(value).split())[:limit]


def _trace_sources(docs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """构建有界的 Trace 来源摘要，避免持久化完整文档与 metadata。"""
    return [
        {
            "source": _bounded_log_text(document.get("source", ""), 255),
            "department": _bounded_log_text(document.get("department", ""), 80),
            "score": document.get("score"),
            "excerpt": _bounded_log_text(document.get("content", ""), 300),
        }
        for document in docs[:5]
    ]


def _vector_dimension(vectorstore: Any) -> int:
    """从已构建的 FAISS 索引读取维度，避免依赖封装库的私有模型属性。"""
    index = getattr(vectorstore, "index", None)
    return int(getattr(index, "d", 0) or 0)


def _restore_chunks_from_vectorstore(vectorstore: Any) -> list[Any]:
    """按 FAISS 物理位置顺序从持久化 docstore 恢复文档块。"""
    position_map = getattr(vectorstore, "index_to_docstore_id", {})
    document_map = getattr(getattr(vectorstore, "docstore", None), "_dict", {})
    chunks = [document_map.get(position_map[position]) for position in sorted(position_map)]
    if any(chunk is None for chunk in chunks):
        raise RuntimeError("FAISS docstore is inconsistent with index mapping")
    return chunks


def _compute_corpus_hash(chunks: list) -> str:
    """Stable corpus fingerprint from chunk content hashes."""
    h = hashlib.sha256()
    for c in sorted(chunks, key=lambda c: c.metadata.get("source", "") + str(c.metadata.get("chunk_index", 0))):
        content_hash = c.metadata.get("content_hash") or hashlib.md5(c.page_content.encode()).hexdigest()
        h.update(content_hash.encode())
    return h.hexdigest()[:16]


def _compute_config_hash(config: Any) -> str:
    """Deterministic hash of chunk/embedding config for manifest."""
    parts = f"{config.chunk_size}:{config.chunk_overlap}:{config.embedding_model}"
    return hashlib.md5(parts.encode()).hexdigest()[:12]


# Module-level singleton — initialized during app startup.
rag_runtime = RAGRuntime()
