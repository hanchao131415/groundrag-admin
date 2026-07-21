# RAG P0/P1 Reliability Design

## 1. 目标

在不引入 Redis、Celery、外部向量库或额外服务进程的前提下，修复当前 RAG 管线中会影响管理后台可用性、索引一致性、部门隔离和长期运行稳定性的 P0/P1 问题。

本设计面向 GitHub 求职演示项目：代码需要体现生产化边界，但仍保持 `uv sync --extra rag && make dev-api` 可直接运行。GitHub Actions 只执行不下载真实模型的轻量验证；真实 bge/FAISS/LLM 链路由本地端到端验收覆盖。

## 2. 范围

### 2.1 本轮包含

1. 将同步文档解析、embedding、FAISS、BM25、reranker 和非流式生成移出 FastAPI 事件循环。
2. 为查询和索引构建设置独立、有界的并发控制。
3. 实现单写者索引构建、临时目录构建、完整校验、原子发布和失败回滚。
4. 使用不可变 runtime snapshot，使在途查询始终读取同一版本索引。
5. 使用统一 manifest 校验 FAISS、BM25、chunk 元数据、部门子索引和配置的一致性。
6. 在构建阶段生成部门 FAISS/BM25 检索结构，避免普通用户请求内临时重建 BM25。
7. 统一管理员和普通用户的 RRF、MMR、reranker、阈值过滤流程。
8. 将问答缓存改为权限隔离的有界 TTL 缓存，并避免持锁执行 embedding 和磁盘 IO。
9. 查询日志记录真实用户 ID，保持失败日志写入不影响主请求。
10. 增加轻量自动化测试、现有 CI 门禁和真实模型页面验收说明。

### 2.2 本轮不包含

- 不引入 Redis、PostgreSQL、Celery、Milvus、对象存储或额外微服务。
- 不更换 embedding、reranker 或 LLM 供应商。
- 不实现分布式锁、多进程共享索引或跨机器热更新。
- 不在 GitHub Actions 下载 torch、sentence-transformers 或真实 bge 模型。
- 不进行检索参数的大规模离线调优；只保证管线一致、可测和可观测。
- 前端 lint/i18n、主包拆分等非 RAG 核心问题进入后续阶段。

## 3. 总体架构

采用“不可变快照 + 单写者构建”模型。

`RAGRuntime` 持有一个当前 `RAGSnapshot` 引用。每个查询在开始时读取一次该引用，并在整个请求中只使用该快照。构建任务在临时目录和局部对象中完成全部工作，不修改当前快照；验证通过后先发布磁盘版本，再以一次引用赋值切换新快照。

```text
query ----> capture current snapshot ----> retrieve/generate ----> finish
                         ^
                         |
build lock -> temp build -> validate -> atomic publish -> swap snapshot
                         |
                       failure -> delete temp -> keep old snapshot
```

该方案保证构建失败不影响旧索引，在途查询不会混用新旧 FAISS、BM25 或部门索引。

## 4. 执行与并发模型

### 4.1 有界执行器

新增 RAG 执行边界，由 runtime 统一调度同步工作：

- `query_executor`：执行 embedding、FAISS、BM25、reranker 和同步非流式生成。
- `build_executor`：执行文档解析、切分、批量 embedding、索引构建和文件持久化。
- 两者均为进程内有界资源，不允许每个请求创建独立线程池。
- 配置提供保守默认值，并允许通过环境变量调整。

事件循环只负责认证、参数校验、状态转换、SSE 协调和异步数据库操作。

### 4.2 背压

- 同一进程只允许一个 build；重复构建请求立即返回稳定的“构建中”业务错误，不排无限队列。
- 查询使用 semaphore 限制同时进入 ML 管线的请求数。
- 获取查询容量应有超时；超时返回服务繁忙，而不是无限等待。
- SSE 的线程到协程队列设置容量，生产者必须等待队列可用，避免慢客户端造成无界内存增长。
- 客户端断开时取消消费并通知生成线程尽快停止；无法中断的底层 SDK 调用允许收尾，但不再向队列写入。

## 5. 索引构建与发布

### 5.1 构建事务

一次构建按以下顺序执行：

1. 获取 build lock，并记录 `build_id`、开始时间和当前版本。
2. 创建与正式索引同文件系统内的临时目录。
3. 加载并切分文档，生成稳定 chunk ID 和语料指纹。
4. 在局部对象中构建全库 FAISS、全库 BM25、部门 FAISS 和部门 BM25。
5. 写入 chunk metadata、hashes 和 manifest。
6. 从临时目录重新加载并校验数量、维度、ID 映射、部门归属和 manifest。
7. 将临时目录原子重命名为版本目录，并原子更新 `CURRENT` 指针文件。
8. 从已发布目录创建新 `RAGSnapshot`，一次替换 runtime 当前引用。
9. 构建成功后再异步清理过旧版本，始终至少保留当前版本和上一个成功版本。

任何步骤失败都记录阶段和异常，删除临时目录并继续服务旧快照。

### 5.2 Manifest

manifest 至少包含：

- `schema_version`
- `build_id` 和 `created_at`
- embedding 模型名和向量维度
- chunk size、chunk overlap 和分词/检索配置版本
- 语料指纹、文档数、chunk 数
- FAISS、BM25、metadata、部门索引文件的名称和 SHA-256
- 部门集合及各部门 chunk 数

启动加载和 BM25 复用必须验证 manifest。缺失、版本不兼容、文件 hash 不一致或计数不一致时，不允许把该版本设为 ready。

## 6. 不可变快照

`RAGSnapshot` 使用冻结的数据结构，包含：

- 版本和 manifest 摘要
- 全库 vectorstore 与 BM25 retriever
- 部门 vectorstore/BM25 映射
- chunk metadata 的只读序列
- 可选 reranker 引用

快照构建完成后不再原地修改。检索产生的 `vector_sim`、`rrf_score`、`rerank_score` 不写回共享 `Document.metadata`，而是在请求局部候选对象中保存，避免并发查询互相污染分数。

状态接口同时报告 `ready`、当前版本、最近成功构建、正在构建阶段和最近失败摘要。

## 7. 统一检索管线

管理员与普通用户共用以下步骤：

1. 根据权限选择全库索引或允许部门的子索引。
2. 并行执行向量召回与已构建的 BM25 召回。
3. 合并跨部门候选并做全局排序。
4. 执行 RRF 融合和 MMR 去重。
5. reranker 可用时统一精排并应用阈值；失败时记录降级并返回 RRF/MMR 结果。
6. 返回 top-k 和结构化得分来源。

普通用户请求不得扫描全部 chunks 或创建新的 BM25Retriever。公共部门作为明确的权限成员参与索引组合。缓存 key 和检索器组合 key 均使用排序、去重后的权限签名。

## 8. 缓存

保留本地实现并通过协议隔离未来适配器。缓存具备：

- 最大条目数和 TTL，默认采用 LRU 淘汰。
- key 包含标准化 query、权限签名、当前索引版本和生成配置摘要。
- 精确命中为 O(1)。
- 语义匹配只扫描同权限、同索引版本的有限候选集合。
- embedding 在锁外计算；锁内只做短小的检查和原子更新。
- 磁盘持久化采用后台批量快照或可恢复日志，不在请求锁内同步写文件。
- 索引切换后旧版本缓存自然不可命中，并可延迟回收。

缓存故障必须降级为 miss，不能阻断问答。

## 9. 审计与错误处理

- API/service 将真实认证用户 ID 传入 runtime，查询日志不再固定写入 `1`。
- 日志保留问题摘要和 hash，不记录完整敏感内容。
- 查询日志写入失败只记录 warning，不覆盖原始问答结果或异常。
- 构建错误返回稳定业务码，并在状态接口提供经过截断和脱敏的摘要。
- 预期的繁忙、构建中、未就绪和索引损坏使用不同错误码，便于前端显示正确状态。
- RAG 模块统一使用 stdlib logger，移除 `print()` 双写。

## 10. 测试与 GitHub 展示

### 10.1 自动化测试

默认测试不下载真实模型。使用确定性 fake embedding 和 fake reranker，验证：

- async API 调用不会在事件循环直接执行同步 ML 函数。
- 查询 semaphore 满载和超时行为。
- 并发 build 只有一个进入，另一个得到“构建中”。
- 构建失败保留旧 snapshot 和 `CURRENT`。
- manifest 缺失、hash 不一致、配置变化触发拒绝加载或重建。
- 在途查询在 snapshot 切换后仍使用旧版本，新查询使用新版本。
- 部门与公共数据隔离，管理员和普通用户走相同后处理阶段。
- 缓存 TTL、LRU、权限签名、索引版本隔离和并发访问。
- 查询日志写入真实用户 ID。
- SSE 慢消费者具有背压，取消后不会继续无界积压。

如果现有 CI 不安装 `faiss-cpu`，原子发布与并发测试使用轻量 fake vectorstore。真实 FAISS 小索引测试作为本地 RAG 测试运行，不强制 GitHub Runner 下载完整 ML 依赖。

### 10.2 GitHub Actions

不新增重型 RAG job。现有 backend job 执行上述轻量测试；测试不得导入 torch、sentence-transformers 或访问模型网络。现有 Ruff、后端测试、前端 lint/build 继续作为提交门禁。

### 10.3 本地真实链路验收

使用 `uv sync --extra rag` 后验证：

1. 从前端上传公共和两个部门的文档。
2. 构建索引并观察阶段、版本和统计信息。
3. 构建期间持续访问管理后台和状态接口，确认无明显阻塞。
4. 使用管理员及不同部门用户验证检索、聊天、缓存和引用隔离。
5. 验证 SSE 正常结束及浏览器中途取消。
6. 人为制造一次构建失败，确认旧索引仍可查询。
7. 修改文档后重建，确认 FAISS 与 BM25 使用同一新版本。

README 最终提供架构说明、验证命令和不含敏感信息的页面截图，便于面试官在不运行真实模型时理解可靠性设计。

## 11. 实施顺序与验收门槛

### 阶段 A：P0 事件循环与背压

完成同步工作卸载、query/build 并发边界和 SSE 有界队列。验收标准是相关并发测试通过，管理 API 在模拟慢 embedding/build 时仍能及时响应。

### 阶段 B：P0 原子索引生命周期

完成单写者构建、版本目录、原子 `CURRENT`、不可变 snapshot 和失败回滚。验收标准是并发构建、构建失败、进程重启加载及在途查询切换测试通过。

### 阶段 C：P1 检索一致性

完成 manifest、部门 BM25、统一检索后处理及共享 metadata 去可变性。验收标准是语料变化不会复用旧 BM25，部门路径不再请求内重建索引，权限及排序测试通过。

### 阶段 D：P1 缓存、审计和证明材料

完成 TTL/LRU 缓存、真实用户 ID、本地真实链路验收和 README 证据。验收标准是缓存边界测试、审计测试、全量后端测试、Ruff、前端 lint/build 和手工验收清单全部通过。

每个阶段单独提交并保持可运行；上一阶段门禁未通过时不进入下一阶段。

## 12. 后续阶段

以下内容不阻塞本轮 RAG P0/P1 修复：

1. 修复 RAG Vue 页面 ESLint/Prettier 问题及完整中英双语 i18n。
2. 增加 RAG 页面组件和 SSE 交互测试。
3. 处理前端主包体积及布局模块静态/动态导入警告。
4. 清理 Pydantic/Tortoise/passlib 弃用警告并增加覆盖率统计。
5. 建立小型检索评测集，量化 Recall@K、MRR、拒答准确率和部门隔离正确率。
6. 在完成正确性基线后再调优 top-k、阈值、RRF、MMR 和 reranker 参数。
