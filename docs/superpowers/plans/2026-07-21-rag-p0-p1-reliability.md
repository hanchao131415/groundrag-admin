# RAG P0/P1 Reliability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在保持单机零外部中间件架构的前提下，使 RAG 查询不阻塞事件循环、索引可原子重建回滚、检索与缓存具备版本和部门一致性，并留下适合 GitHub 求职展示的自动化与手工验证证据。

**Architecture:** `RAGRuntime` 通过进程内有界执行器卸载同步 ML 工作，并让每个请求捕获一次冻结的 `RAGSnapshot`。索引由单写者在版本临时目录中构建，manifest 校验通过后原子更新 `CURRENT` 并替换快照；检索、缓存和审计都显式携带权限签名、索引版本和真实用户身份。

**Tech Stack:** Python 3.12、FastAPI、asyncio、Tortoise ORM、FAISS/LangChain（本地真实链路）、pytest/pytest-asyncio、Vue 3 页面手工验收、GitHub Actions 轻量门禁。

---

## 文件结构

- Create: `app/rag/services/execution.py`：进程内有界执行器、查询容量和构建单写者边界。
- Create: `app/rag/services/index_manifest.py`：manifest 数据结构、语料/文件 hash、读写与校验。
- Create: `app/rag/services/snapshot.py`：冻结的 `RAGSnapshot`、版本目录和 `CURRENT` 发布协议。
- Create: `app/rag/services/cache_backend.py`：缓存协议及有界 TTL/LRU 本地实现。
- Modify: `app/rag/services/rag_runtime.py`：生命周期编排、快照捕获、构建发布、真实用户审计。
- Modify: `app/rag/services/search.py`：传递真实用户 ID，异步调用缓存接口，映射稳定业务错误。
- Modify: `app/rag/modules/index_construction.py`：面向目标目录构建/保存，不原地修改当前索引。
- Modify: `app/rag/modules/retrieval_optimization.py`：消费预构建部门检索器并统一后处理，不修改共享 metadata。
- Modify: `app/rag/modules/cache_service.py`：删除旧无界 JSONL 实现，保留兼容导出或迁移到新 backend。
- Modify: `app/rag/modules/config.py`：新增并发、超时、TTL、容量和索引保留配置。
- Modify: `app/rag/api/indexing.py`、`app/rag/api/status.py`：构建中/繁忙错误及版本化状态。
- Modify: `tests/test_rag_services.py`、`tests/test_rag_api.py`：服务与 API 合同回归。
- Create: `tests/test_rag_execution.py`：事件循环卸载、容量限制和 SSE 背压测试。
- Create: `tests/test_rag_index_lifecycle.py`：manifest、原子发布、回滚和 snapshot 切换测试。
- Create: `tests/test_rag_retrieval.py`：部门索引、统一 rerank 和共享 metadata 不可变测试。
- Create: `tests/test_rag_cache.py`：TTL/LRU、权限/版本隔离和并发测试。
- Modify: `.env.example`：补充 RAG 并发与缓存配置说明。
- Modify: `README.md`、`README-en.md`：补充架构、验证命令和页面验收清单。

## Task 1：建立同步工作执行边界

**Files:**
- Create: `app/rag/services/execution.py`
- Modify: `app/rag/modules/config.py`
- Modify: `app/rag/services/rag_runtime.py`
- Create: `tests/test_rag_execution.py`
- Modify: `.env.example`

- [ ] **Step 1: 写事件循环卸载的失败测试**

在 `tests/test_rag_execution.py` 创建一个会记录线程 ID 的同步函数，断言它不在事件循环线程执行：

```python
@pytest.mark.asyncio
async def test_run_query_moves_sync_work_off_event_loop():
    loop_thread = threading.get_ident()
    execution = RAGExecution(query_workers=1, query_limit=1, acquire_timeout=0.1)

    worker_thread = await execution.run_query(threading.get_ident)

    assert worker_thread != loop_thread
    await execution.close()
```

再增加 `test_query_capacity_times_out_instead_of_waiting_forever`，让第一个任务占满容量，断言第二个任务抛出 `RAGBusyError`。

- [ ] **Step 2: 运行测试并确认失败**

Run: `uv run pytest tests/test_rag_execution.py -v`

Expected: FAIL，提示 `app.rag.services.execution` 或 `RAGExecution` 不存在。

- [ ] **Step 3: 实现最小有界执行器**

在 `execution.py` 定义稳定异常和生命周期：

```python
class RAGBusyError(RuntimeError):
    pass


class RAGBuildInProgressError(RuntimeError):
    pass


class RAGExecution:
    def __init__(self, query_workers: int, query_limit: int, acquire_timeout: float):
        self._query_pool = ThreadPoolExecutor(max_workers=query_workers, thread_name_prefix="rag-query")
        self._query_slots = asyncio.Semaphore(query_limit)
        self._build_lock = asyncio.Lock()
        self._acquire_timeout = acquire_timeout

    async def run_query(self, func, /, *args):
        try:
            await asyncio.wait_for(self._query_slots.acquire(), timeout=self._acquire_timeout)
        except TimeoutError as exc:
            raise RAGBusyError("RAG_QUERY_BUSY") from exc
        try:
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(self._query_pool, functools.partial(func, *args))
        finally:
            self._query_slots.release()
```

`try_build()` 使用 `asyncio.Lock`，发现已锁定时立即抛出 `RAGBuildInProgressError`，不得排队。`close()` 关闭线程池。

- [ ] **Step 4: 把查询同步阶段接入执行器**

在 `RAGRuntime.__init__` 创建一个共享 `RAGExecution`。将 `retrieve()` 内的同步检索和 `_generate()` 内的同步非流式生成分别包装为纯同步私有函数，再通过 `await self._execution.run_query(...)` 调用。

流式生成仍使用专用线程桥接，但不得复用可变的 `self._loop`；循环对象通过闭包局部变量传入线程。

- [ ] **Step 5: 增加配置并验证**

在 `RAGConfig` 和 `.env.example` 增加：

```text
RAG_QUERY_WORKERS=2
RAG_QUERY_CONCURRENCY=2
RAG_QUERY_ACQUIRE_TIMEOUT=2.0
RAG_SSE_QUEUE_SIZE=32
```

配置必须验证为正数；非法值启动时给出明确错误。

Run: `uv run pytest tests/test_rag_execution.py tests/test_rag_services.py -v`

Expected: PASS，且慢同步函数测试期间事件循环探针仍能运行。

- [ ] **Step 6: 运行静态检查并提交**

Run: `uv run ruff check app tests`

Expected: `All checks passed!`

Commit:

```bash
git add app/rag/services/execution.py app/rag/modules/config.py app/rag/services/rag_runtime.py tests/test_rag_execution.py .env.example
git commit -m "perf: isolate synchronous RAG work"
```

## Task 2：为 SSE 增加背压和取消传播

**Files:**
- Modify: `app/rag/services/rag_runtime.py`
- Modify: `app/rag/api/search.py`
- Modify: `tests/test_rag_execution.py`

- [ ] **Step 1: 写有界队列和取消的失败测试**

使用 fake 同步生成器快速产生 100 个 token，消费端在第 2 个 token 后关闭 async generator：

```python
@pytest.mark.asyncio
async def test_stream_cancel_stops_enqueuing_tokens(runtime_with_stream_generator):
    stream = runtime_with_stream_generator.ask_stream("question", user_id=7)
    async for event in stream:
        if event["type"] == "token":
            await stream.aclose()
            break

    assert runtime_with_stream_generator.stream_bridge.peak_queue_size <= 32
    assert runtime_with_stream_generator.stream_bridge.cancelled is True
```

另测生成线程异常只产生一次 `error` 事件并可靠结束。

- [ ] **Step 2: 运行测试并确认失败**

Run: `uv run pytest tests/test_rag_execution.py -k stream -v`

Expected: FAIL，当前队列无上限且没有取消信号。

- [ ] **Step 3: 实现请求局部流桥接**

在 `ask_stream()` 内使用 `asyncio.Queue(maxsize=config.sse_queue_size)` 和 `threading.Event`。生产线程每次投递前检查取消标志，通过 `run_coroutine_threadsafe(...).result()` 等待队列容量；async generator 的 `finally` 设置取消标志并等待 executor future 收尾。

不得把 loop、queue 或 cancel event 写入 `RAGRuntime` 实例字段。

- [ ] **Step 4: 验证 SSE 顺序和回归**

Run: `uv run pytest tests/test_rag_execution.py tests/test_rag_services.py tests/test_rag_api.py -v`

Expected: PASS；事件顺序保持 `sources -> token* -> done`，错误路径为 `sources? -> error`。

- [ ] **Step 5: 提交**

```bash
git add app/rag/services/rag_runtime.py app/rag/api/search.py tests/test_rag_execution.py
git commit -m "fix: add backpressure to RAG streams"
```

## Task 3：定义 manifest 和不可变 snapshot

**Files:**
- Create: `app/rag/services/index_manifest.py`
- Create: `app/rag/services/snapshot.py`
- Create: `tests/test_rag_index_lifecycle.py`

- [ ] **Step 1: 写 manifest 往返与损坏检测测试**

测试固定 manifest 写入后可读取；修改任一索引文件后必须拒绝：

```python
def test_manifest_rejects_modified_artifact(tmp_path):
    artifact = tmp_path / "index.faiss"
    artifact.write_bytes(b"valid")
    manifest = IndexManifest.create(build_id="b1", artifacts=[artifact], corpus_hash="abc", config_hash="cfg")
    manifest.write(tmp_path / "manifest.json")
    artifact.write_bytes(b"tampered")

    with pytest.raises(IndexValidationError, match="ARTIFACT_HASH_MISMATCH"):
        IndexManifest.load_and_validate(tmp_path)
```

覆盖 `schema_version`、embedding model、vector dimension、chunk 配置、语料 hash、部门计数和 SHA-256。

- [ ] **Step 2: 写 snapshot 冻结测试**

构造 `RAGSnapshot`，断言字段不能重新赋值，部门映射使用 `MappingProxyType`，chunks 使用 tuple；两个请求捕获的旧引用在 runtime 切换后仍保持旧版本。

- [ ] **Step 3: 运行测试并确认失败**

Run: `uv run pytest tests/test_rag_index_lifecycle.py -v`

Expected: FAIL，两个新模块不存在。

- [ ] **Step 4: 实现 manifest**

使用冻结 dataclass 和标准库 JSON/hashlib，不引入新依赖：

```python
@dataclass(frozen=True)
class IndexManifest:
    schema_version: int
    build_id: str
    created_at: str
    corpus_hash: str
    config_hash: str
    embedding_model: str
    vector_dimension: int
    document_count: int
    chunk_count: int
    departments: Mapping[str, int]
    artifacts: Mapping[str, str]
```

写入使用同目录临时文件加 `os.replace`。校验错误使用稳定错误码，不在异常中泄露绝对路径。

- [ ] **Step 5: 实现 snapshot 与版本路径协议**

`snapshot.py` 定义：

```python
@dataclass(frozen=True)
class RAGSnapshot:
    version: str
    manifest: IndexManifest
    vectorstore: object
    bm25_retriever: object
    department_vectorstores: Mapping[str, object]
    department_bm25: Mapping[str, object]
    chunks: tuple[object, ...]
    reranker: object | None
```

正式目录结构固定为 `versions/<build_id>/...` 和 UTF-8 文本 `CURRENT`。`resolve_current_version()` 必须拒绝路径穿越和不存在目录。

- [ ] **Step 6: 验证并提交**

Run: `uv run pytest tests/test_rag_index_lifecycle.py -v`

Expected: PASS。

```bash
git add app/rag/services/index_manifest.py app/rag/services/snapshot.py tests/test_rag_index_lifecycle.py
git commit -m "feat: define versioned RAG index snapshots"
```

## Task 4：实现单写者、原子发布和失败回滚

**Files:**
- Modify: `app/rag/modules/index_construction.py`
- Modify: `app/rag/services/rag_runtime.py`
- Modify: `app/rag/api/indexing.py`
- Modify: `app/rag/api/status.py`
- Modify: `tests/test_rag_index_lifecycle.py`
- Modify: `tests/test_rag_api.py`

- [ ] **Step 1: 写并发构建失败测试**

让第一个 fake build 停在 event 上，第二次调用必须立即抛 `RAGBuildInProgressError("RAG_BUILD_IN_PROGRESS")`，不能进入构建函数。

- [ ] **Step 2: 写失败回滚测试**

先发布版本 `v1`，再让 `v2` 在 manifest 校验前失败，断言：

```python
assert runtime.snapshot.version == "v1"
assert read_current(index_root) == "v1"
assert not any(path.name.startswith(".build-") for path in index_root.iterdir())
```

再写在途查询测试：旧查询捕获 `v1` 后暂停，发布 `v2`，旧查询返回 `v1` 数据，新查询返回 `v2` 数据。

- [ ] **Step 3: 运行测试并确认失败**

Run: `uv run pytest tests/test_rag_index_lifecycle.py -k "build or rollback or snapshot" -v`

Expected: FAIL，当前 runtime 会原地修改索引。

- [ ] **Step 4: 让索引构造器面向目标目录和局部对象**

把 `IndexConstructionModule.build_vector_index()` 调整为返回新 vectorstore；`save_index(target_dir, vectorstore)` 明确写入目标目录。构建过程中不得赋值 `self.vectorstore`，只有加载已发布版本时才设置兼容字段。

- [ ] **Step 5: 实现构建状态和原子发布**

在 runtime 中保留冻结的 `BuildStatus`：`idle/building/succeeded/failed`、build ID、阶段、时间和脱敏错误。构建流程进入 build executor，写 `.build-<uuid>`，校验后重命名到 `versions/<uuid>`，最后用临时 `CURRENT.tmp` 加 `os.replace` 发布。

磁盘发布成功但 snapshot 加载失败时，将 `CURRENT` 回退到前一版本并保持旧 snapshot。

- [ ] **Step 6: 映射 API 状态**

`POST /rag/index/build` 遇到构建中返回 HTTP 409 和 `RAG_BUILD_IN_PROGRESS`；构建容量/资源不足返回 503。`GET /rag/status` 和 `/rag/index/info` 增加 `index_version`、`build_state`、`build_stage`、`last_success_at`、`last_error`。

- [ ] **Step 7: 验证并提交**

Run: `uv run pytest tests/test_rag_index_lifecycle.py tests/test_rag_api.py -v`

Expected: PASS。

```bash
git add app/rag/modules/index_construction.py app/rag/services/rag_runtime.py app/rag/api/indexing.py app/rag/api/status.py tests/test_rag_index_lifecycle.py tests/test_rag_api.py
git commit -m "feat: publish RAG indexes atomically"
```

## Task 5：预构建部门 BM25 并统一检索管线

**Files:**
- Modify: `app/rag/modules/retrieval_optimization.py`
- Modify: `app/rag/services/rag_runtime.py`
- Modify: `app/rag/services/snapshot.py`
- Create: `tests/test_rag_retrieval.py`

- [ ] **Step 1: 写普通用户不重建 BM25 的失败测试**

给 `BM25Retriever.from_documents` 设置会失败的 spy，在 snapshot 已包含部门 BM25 时执行普通用户检索，断言 spy 调用次数为 0。

- [ ] **Step 2: 写统一后处理测试**

使用记录调用的 fake reranker，分别执行管理员和普通用户检索，断言两者都按顺序经过 RRF、MMR、reranker 和 threshold；reranker 抛错时两者都降级到 RRF/MMR。

- [ ] **Step 3: 写共享 metadata 不变测试**

并发执行两个不同 query，fake vectorstore 返回相同 `Document` 对象。结束后原始 `Document.metadata` 不得出现 `vector_sim`、`rrf_score` 或 `rerank_score`。

- [ ] **Step 4: 运行测试并确认失败**

Run: `uv run pytest tests/test_rag_retrieval.py -v`

Expected: FAIL，当前部门路径请求内构建 BM25、跳过 reranker并修改共享 metadata。

- [ ] **Step 5: 引入请求局部候选类型**

在 `retrieval_optimization.py` 定义内部冻结类型：

```python
@dataclass(frozen=True)
class RetrievalCandidate:
    document: Document
    vector_score: float | None = None
    rrf_score: float = 0.0
    rerank_score: float | None = None
```

所有评分返回新 candidate，不写 `Document.metadata`。最终 API 映射再生成新的结果字典。

- [ ] **Step 6: 在构建阶段生成部门检索结构**

按 department 一次分桶，同时构建部门 FAISS 和 BM25，写入版本目录并装入 snapshot。普通用户只合并允许部门和“公共”的预构建召回结果；不得遍历全库 chunks 创建 retriever。

- [ ] **Step 7: 统一后处理函数**

管理员和普通用户只在候选来源上不同，统一调用：

```python
def finalize_candidates(query, vector_candidates, bm25_candidates, *, reranker, top_k, threshold):
    fused = rrf_fuse(vector_candidates, bm25_candidates)
    diverse = mmr_deduplicate(fused)
    ranked = rerank_or_fallback(query, diverse, reranker)
    return apply_threshold(ranked, threshold)[:top_k]
```

- [ ] **Step 8: 验证并提交**

Run: `uv run pytest tests/test_rag_retrieval.py tests/test_rag_services.py -v`

Expected: PASS。

```bash
git add app/rag/modules/retrieval_optimization.py app/rag/services/rag_runtime.py app/rag/services/snapshot.py tests/test_rag_retrieval.py
git commit -m "perf: prebuild department RAG retrievers"
```

## Task 6：实现版本化有界 TTL/LRU 缓存

**Files:**
- Create: `app/rag/services/cache_backend.py`
- Modify: `app/rag/modules/cache_service.py`
- Modify: `app/rag/modules/config.py`
- Modify: `app/rag/services/rag_runtime.py`
- Modify: `app/rag/services/search.py`
- Create: `tests/test_rag_cache.py`

- [ ] **Step 1: 写 TTL、LRU 和隔离失败测试**

使用可注入 fake clock：容量 2 时插入 3 项应淘汰最久未使用项；时间超过 TTL 后 miss；相同 query 在不同权限签名或 index version 下不得互相命中。

```python
assert await cache.get(CacheKey("q", "IT,公共", "v1", "g1")) == "a1"
assert await cache.get(CacheKey("q", "财务,公共", "v1", "g1")) is None
assert await cache.get(CacheKey("q", "IT,公共", "v2", "g1")) is None
```

- [ ] **Step 2: 写锁外 embedding 测试**

让 fake embedding 阻塞，同时执行另一个精确缓存读取；精确读取必须在 embedding 释放前完成，证明慢计算未持缓存锁。

- [ ] **Step 3: 运行测试并确认失败**

Run: `uv run pytest tests/test_rag_cache.py -v`

Expected: FAIL，新缓存协议不存在。

- [ ] **Step 4: 定义缓存协议和本地实现**

```python
class CacheBackend(Protocol):
    async def get(self, key: CacheKey, query: str) -> str | None: ...
    async def put(self, key: CacheKey, query: str, answer: str) -> None: ...
    async def clear(self) -> None: ...
```

本地实现使用 `OrderedDict`、`asyncio.Lock`、最大容量和 TTL。embedding 在第一次短锁读取后计算，随后第二次短锁确认并更新；语义候选必须先按权限、版本、生成配置过滤并受固定上限约束。

- [ ] **Step 5: 处理持久化边界**

本阶段不保留请求内逐条 JSONL 追加。关闭或显式 checkpoint 时，将有效条目写入临时 JSON 文件并 `os.replace`；损坏文件记录 warning 后从空缓存启动。注释说明本地适配器满足演示零依赖，未来 Redis 只需替换协议实现。

- [ ] **Step 6: 接入 runtime 和配置**

增加：

```text
RAG_CACHE_MAX_ENTRIES=512
RAG_CACHE_TTL_SECONDS=1800
RAG_CACHE_SEMANTIC_CANDIDATES=64
```

`cache_lookup/cache_store` 改为 async，key 包含标准化权限签名、`snapshot.version` 和生成配置 hash。更新 `SearchService` 的所有调用点为 `await`。

- [ ] **Step 7: 验证并提交**

Run: `uv run pytest tests/test_rag_cache.py tests/test_rag_services.py -v`

Expected: PASS。

```bash
git add app/rag/services/cache_backend.py app/rag/modules/cache_service.py app/rag/modules/config.py app/rag/services/rag_runtime.py app/rag/services/search.py tests/test_rag_cache.py tests/test_rag_services.py
git commit -m "feat: bound and version RAG answer cache"
```

## Task 7：修复真实用户审计与稳定错误合同

**Files:**
- Modify: `app/rag/services/search.py`
- Modify: `app/rag/services/rag_runtime.py`
- Modify: `app/rag/api/indexing.py`
- Modify: `tests/test_rag_services.py`
- Modify: `tests/test_rag_api.py`

- [ ] **Step 1: 写真实 user_id 失败测试**

创建 ID 非 1 的用户，通过 `SearchService.chat()` 执行 fake 问答，读取 `RAGQueryLog` 并断言 `user_id == user.id`。失败路径也必须记录同一用户。

- [ ] **Step 2: 写错误映射测试**

分别触发 `RAGBusyError`、`RAGBuildInProgressError`、未就绪和 manifest 损坏，断言 HTTP 状态及稳定 detail：

```text
503 RAG_QUERY_BUSY
409 RAG_BUILD_IN_PROGRESS
503 RAG_NOT_READY
503 RAG_INDEX_INVALID
```

- [ ] **Step 3: 运行测试并确认失败**

Run: `uv run pytest tests/test_rag_services.py tests/test_rag_api.py -k "user_id or busy or build_in_progress or index_invalid" -v`

Expected: FAIL，当前 SQL 固定 user_id=1 且错误统一为字符串 503。

- [ ] **Step 4: 贯穿真实身份**

将 runtime 公共签名统一为 `user_id: int` 和仅用于展示的 `username: str = ""`。`_write_query_log()` 参数增加 `user_id`，SQL placeholder 使用该值。不得从 username 反查用户。

- [ ] **Step 5: 集中错误映射**

在 service/API 边界映射领域异常；runtime 不依赖 `HTTPException`。错误响应继续遵循项目现有格式，不将内部路径或完整异常暴露给前端。

- [ ] **Step 6: 删除 print 双写并验证日志**

删除 `rag_runtime._log()` 中的 `print()`，只使用 `app.rag.modules.logging_config` 的 logger。测试用 `caplog` 断言构建失败包含 build ID 和 stage，但不包含问题全文或绝对文档路径。

- [ ] **Step 7: 验证并提交**

Run: `uv run pytest tests/test_rag_services.py tests/test_rag_api.py -v`

Expected: PASS。

```bash
git add app/rag/services/search.py app/rag/services/rag_runtime.py app/rag/api/indexing.py tests/test_rag_services.py tests/test_rag_api.py
git commit -m "fix: preserve RAG user audit identity"
```

## Task 8：全量验证和 GitHub 求职展示材料

**Files:**
- Modify: `.github/workflows/ci.yml`（仅在轻量测试需要显式筛选时修改）
- Modify: `README.md`
- Modify: `README-en.md`
- Create: `docs/design/rag-runtime-verification.md`

- [ ] **Step 1: 确认轻量测试不加载 ML 依赖**

Run:

```powershell
uv sync --frozen
uv run pytest tests/test_rag_execution.py tests/test_rag_index_lifecycle.py tests/test_rag_retrieval.py tests/test_rag_cache.py -v
```

Expected: PASS；命令不访问 Hugging Face，不导入 torch/sentence-transformers。若测试意外依赖 FAISS，替换为 fake vectorstore，不向默认 CI 添加完整 `rag` extra。

- [ ] **Step 2: 运行完整后端门禁**

Run:

```powershell
uv run ruff check app tests migrations
uv run pytest -v
```

Expected: Ruff 通过，全部测试通过，无未处理协程或线程泄漏 warning。

- [ ] **Step 3: 运行前端现有门禁并如实记录结果**

Run:

```powershell
Set-Location web
pnpm test
pnpm lint
pnpm build
```

Expected: test/build 通过。`pnpm lint` 当前已有 RAG 页面格式问题；本计划不顺带大规模修改 UI，若仍失败，在验证文档中列为后续阶段，不能把总体任务声明为全绿。

- [ ] **Step 4: 编写真实模型页面验收清单**

在 `docs/design/rag-runtime-verification.md` 写出可复现步骤：

```powershell
uv sync --extra rag
make dev-api
make dev-web
```

清单必须覆盖公共/两个部门上传、首次构建、构建中后台响应、管理员/部门用户检索与聊天、缓存隔离、SSE 完成/取消、故障构建回滚、文档修改后 FAISS/BM25 版本同步。

- [ ] **Step 5: 更新中英文 README**

加入同一架构说明和验证入口，明确：

- 零外部中间件是作品集取舍。
- 同步 ML 通过有界执行器隔离。
- 索引采用 manifest、版本目录和原子 snapshot 切换。
- GitHub CI 使用 fake embedding 的轻量可靠性测试。
- 真实模型结果来自本地页面验收，不声称 CI 做了模型质量评测。

- [ ] **Step 6: 检查工作区和敏感文件**

Run:

```powershell
git status --short
git diff --check
git ls-files .env data web/node_modules web/dist
```

Expected: `.env`、`data/`、`web/node_modules/`、`web/dist/` 未进入本次暂存范围；只提交计划内源码、测试和文档。

- [ ] **Step 7: 最终提交**

```bash
git add .github/workflows/ci.yml README.md README-en.md docs/design/rag-runtime-verification.md
git commit -m "docs: demonstrate RAG runtime reliability"
```

如果 `.github/workflows/ci.yml` 无需修改，不得为了制造 diff 而改动它，也不要加入 `git add`。

## 后续阶段（不在本计划实施）

1. 修复所有 RAG Vue 页面的 ESLint/Prettier 错误并完成中英文 i18n。
2. 为上传、构建状态轮询、SSE 取消和权限按钮增加前端组件测试。
3. 拆分约 666 KB 主包并消除 layout 静态/动态重复导入警告。
4. 清理 Pydantic、Tortoise、passlib 弃用警告并引入覆盖率门槛。
5. 建立版本化检索评测集，测量 Recall@K、MRR、拒答准确率和部门泄漏率。
6. 只有在评测集稳定后，才调整 top-k、RRF、MMR、向量阈值和 reranker 阈值。
