# RAG Runtime 可靠性验证清单

> 基于 `docs/superpowers/plans/2026-07-21-rag-p0-p1-reliability.md` 实施后的验收步骤

## 自动化门禁（无需真实模型）

### 后端

```powershell
uv sync --frozen
uv run ruff check app tests migrations
uv run pytest -v
```

预期：ruff 通过，**66 个测试全部通过**，不加载 torch/sentence-transformers/FAISS。

### 前端

```powershell
cd web
pnpm test
pnpm build
```

预期：15 个测试通过，build 成功。

> **已知**: `pnpm lint` 当前有 RAG 页面 Prettier 格式问题，属于后续阶段（前端 lint/i18n），不阻塞本可靠性验证。

## 本地真实链路验收（需 `uv sync --extra rag`）

### 1. 启动

```powershell
uv sync --extra rag
make dev-api    # :8000
make dev-web    # :3100
```

### 2. 构建

- [ ] 上传公共/IT 部/财务部文档
- [ ] 触发构建，观察 `GET /rag/status` 返回 `build_state: "building"`，stage 依次为 `loading → chunking → embedding → dept_index → publishing`
- [ ] 完成后 `build_state: "succeeded"`，`index_version` 非空

### 3. 并发行为

- [ ] 构建中再次触发 → HTTP 409 `RAG_BUILD_IN_PROGRESS`
- [ ] 构建期间访问管理后台 → 无明显阻塞

### 4. 权限隔离

- [ ] 超管 → 全库结果
- [ ] IT 部用户 → 仅 IT 部 + 公共
- [ ] 财务部用户 → 仅财务部 + 公共

### 5. 缓存

- [ ] 重复提问 → 第二次 trace_id=cache-hit
- [ ] 不同部门用户相同问题 → 缓存不共享
- [ ] 重建索引后 → 旧缓存不命中

### 6. SSE

- [ ] token 逐字输出，顺序 sources → token* → done
- [ ] 浏览器取消不崩溃

### 7. 故障恢复

- [ ] 破坏 CURRENT 文件 → 状态报错不崩溃
- [ ] 删除索引文件 → manifest 校验失败，标记未就绪
- [ ] 重建 → 恢复可用

## 测试覆盖

| 测试文件 | 数量 | 覆盖 |
|----------|------|------|
| `test_rag_execution.py` | 9 | 事件循环隔离、容量、build锁、SSE背压/取消 |
| `test_rag_index_lifecycle.py` | 19 | manifest校验/防篡改、snapshot不可变、快照隔离、构建回滚、CURRENT |
| `test_rag_retrieval.py` | 7 | RetrievalCandidate、RRF、MMR、阈值过滤 |
| `test_rag_cache.py` | 7 | TTL、LRU、权限/版本隔离 |
| `test_rag_services.py` | 20 | 部门解析、检索/聊天、缓存、错误映射 |
| `test_rag_api.py` | 7 | 路由、权限、状态公开 |

## 后续阶段

1. 修复 RAG Vue 页面 Prettier/ESLint
2. 集成 `RetrievalCandidate` 管道到实际检索路径
3. 前端组件 + SSE 交互测试
4. 清理 Pydantic/Tortoise/passlib 弃用警告
5. 建立检索评测集（Recall@K、MRR、部门隔离）
