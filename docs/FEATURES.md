# GroundRAG Admin 功能文档

## 概述

GroundRAG Admin 是一个企业级 RAG（检索增强生成）知识库管理系统，集成 FastAPI 后台管理与 GroundRAG 智能问答引擎。系统支持部门级权限隔离、混合检索、多格式文档解析、LLM 生成回答等完整 RAG 能力，所有功能通过统一的 Vue 管理界面操作。

## 用户角色

| 角色 | 说明 |
|------|------|
| **超级管理员 (Superuser)** | 全局访问权限，不受部门限制，可管理系统配置 |
| **普通管理员** | 拥有管理权限，但受部门范围限制 |
| **普通用户** | 仅可使用知识检索和智能问答功能 |

---

## 一、超级管理员功能

### 1.1 工作台

登录后默认进入的仪表板页面，展示系统概览信息。

### 1.2 系统管理

#### 用户管理
- 创建、编辑、删除系统用户
- 为用户分配角色和部门
- 重置用户密码
- 支持多部门关联（一个用户可属于多个部门）

#### 角色管理
- 创建、编辑、删除角色
- 为角色分配菜单权限和 API 权限
- 细粒度的功能权限控制

#### 菜单管理
- 管理侧边栏菜单结构
- 设置菜单图标、排序、父子关系
- 控制菜单的可见性和权限

#### 部门管理
- 创建部门组织结构
- 支持部门层级（父子部门）
- 部门是知识库权限隔离的基础

#### API 管理
- 查看和刷新所有 API 端点
- 为角色分配 API 访问权限
- 确保 RAG 端点受权限保护

#### 审计日志
- 查看所有用户的操作记录
- 按用户、模块、时间筛选
- 完整的操作追踪链路

### 1.3 个人中心
- 修改个人密码
- 查看个人信息

---

## 二、RAG 知识管理（管理员 + 授权用户）

### 2.1 智能问答

基于知识库内容的智能问答系统,采用**两阶段流式(SSE)**渲染,突出"可解释"亮点。

**功能特性：**
- **流式输出**:基于 SSE(Server-Sent Events),回答逐字流入,无需等待整段生成
- **两阶段渲染**:检索完成后立即展示来源卡片(文档/分数/部门),再开始流式生成回答 —— 面试官一眼看到"检索-生成分离"
- 自然语言提问，基于知识库文档内容生成回答
- 回答附带参考来源和相似度评分(支持部门隔离)
- 反幻觉:prompt 强制引用 `[文档X]`,检索为空时拒答
- 答案缓存——相同问题秒级返回（精确匹配 + 语义匹配），命中时标注 `cache-hit`
- 实时元数据:trace_id、token 用量、检索/生成耗时

**使用流程：**
1. 在输入框输入问题,点击「提问」或按回车
2. **阶段一(检索)**:几秒后,检索到的文档卡片立即出现,每张带部门 Tag 和分数百分比
3. **阶段二(生成)**:回答逐字流入,带闪烁光标,右上角显示"生成中…"
4. **收尾**:显示 trace_id + token 用量

**技术链路(SSE 事件流):**
```
POST /rag/chat/stream  (text/event-stream)
  ├─ event: sources  → 检索到的文档数组(立即下发)
  ├─ event: token    → 生成文本块(逐个发送,前端逐字拼接)
  ├─ event: done     → trace_id / 用量 / 耗时(或缓存命中的整段答案)
  └─ event: error    → 异常信息
```
后端把同步的 LLM 流式生成器(`chain.stream`)用 `run_in_executor` + `asyncio.Queue` 桥接到事件循环,避免阻塞其他请求。前端用原生 `fetch` + `ReadableStream` 解析 SSE(axios 不支持流式响应)。

### 2.2 知识搜索

不经过 LLM 的纯检索功能，快速查找知识库中的相关内容。

**功能特性：**
- 关键词搜索知识库内容
- 可调整返回结果数量（1-20 条）
- 显示每条结果的来源文档和相关度评分
- 部门标签——标识内容所属部门
- 内容预览（前 500 字符）

**与智能问答的区别：**
| 维度 | 知识搜索 | 智能问答 |
|------|----------|----------|
| 返回内容 | 原始文档片段 | LLM 生成的总结回答 |
| 速度 | 快（无 LLM 调用） | 较慢（含 LLM 推理） |
| 适用场景 | 精确查找原文 | 综合理解与归纳 |

### 2.3 知识库管理

管理知识库的创建、编辑和部门关联。

**功能列表：**
- 创建知识库（名称、描述、关联部门）
- 启用/禁用知识库
- 编辑知识库信息
- 删除知识库（软删除）
- 分页查询和按名称搜索

**权限规则：**
- 超级管理员：可管理所有知识库
- 普通用户：只能看到自己部门关联的知识库
- 创建/编辑时，关联部门必须在用户权限范围内

### 2.4 文档管理

管理知识库中的文档元数据。

**功能列表：**
- 创建文档记录（文件名、类型、大小、SHA256 哈希）
- 编辑待上传状态的文档信息
- 删除文档（软删除）
- 查看文档处理状态

**文档状态流转：**
```
待上传(pending_upload) → 已上传(uploaded)
→ 解析中(parsing) → 就绪(ready)
                    → 失败(error)
```

**重要限制：**
- 仅「待上传」状态的文档可编辑身份信息（文件名、哈希等）
- 一旦进入「已上传」之后的状态，身份字段锁定不可修改
- 同一知识库 + 同一部门下，SHA256 相同的文档不允许重复创建

**支持的文件格式：**
| 格式 | 说明 |
|------|------|
| PDF | 支持文字层提取，扫描件 OCR 兜底 |
| DOCX | 段落文本提取 |
| XLSX/XLS | 表格行转自然语言，自动检测转置表 |
| MD | Markdown 全文解析 |
| TXT | 纯文本 |

### 2.5 RAG 状态

实时查看 RAG 系统的运行状态。

**监控指标：**
| 指标 | 说明 |
|------|------|
| 就绪状态 | RAG 服务是否可用 |
| 索引状态 | FAISS 索引是否已加载 |
| 文档块数 | 已索引的知识块总数 |
| 部门索引数 | 按部门拆分的子索引数量 |
| 嵌入模型 | 当前使用的 embedding 模型名称 |
| 初始化告警 | 模块初始化失败时的错误信息 |

---

## 三、权限体系

### 3.1 双重权限控制

```
请求 → API 权限检查 → 部门范围检查 → 业务逻辑
        (角色-API)    (用户-部门)
```

### 3.2 部门权限隔离

- 每个用户可关联一个或多个部门
- 知识库与部门关联，文档归属于具体部门
- 用户只能检索和查看有权限部门的知识
- 超级管理员跳过部门检查，全局可访问
- 公共部门文档对所有用户可见

### 3.3 软删除与数据完整性

- 知识库和文档采用软删除（标记 `is_deleted` 而非物理删除）
- 已删除的知识库不会在列表中显示
- 已禁用或已删除的知识库中的文档不会出现在检索结果中
- 已删除部门下的文档不会出现在检索结果中

---

## 四、检索技术栈

### 4.1 混合检索流水线

```
① 向量检索 (FAISS IndexFlatIP)
   - 语义匹配，理解同义词和上下文
   - 默认召回 top-5

② BM25 关键词检索
   - 精确关键词匹配
   - 中文分词 + 技术术语注册表
   - 默认召回 top-5

③ RRF 融合 (Reciprocal Rank Fusion)
   - 将两路检索结果按排名融合
   - k=60 平滑参数

④ MMR 多样性去重
   - 去除内容高度重复的结果
   - 保证检索结果的多样性

⑤ Reranker 精排 (bge-reranker)
   - 交叉编码器重新打分
   - 分数低于阈值的结果丢弃

⑥ 部门过滤
   - 按用户权限过滤检索结果
   - 优先走部门子索引（先过滤），回退全库后过滤
```

### 4.2 文档处理

```
原始文档 → 多格式解析 → 表格感知切分
→ 父子分块保留 → embedding → FAISS索引
```

---

## 五、本地开发调试

### 5.1 前置准备

```bash
# Python 依赖（使用 uv 管理）
uv sync

# 前端依赖（使用 pnpm 管理）
cd web && pnpm install && cd ..
```

### 5.2 配置环境变量

后端默认使用项目根目录的 `.env`，已提供模板，直接复制即可：

```bash
cp .env.example .env
```

`.env` 开发配置内容：

```ini
APP_ENV=development
DEBUG=false
SECRET_KEY=change-me
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=60
DATABASE_PATH=data/db.sqlite3
CORS_ORIGINS=["http://localhost:3100"]
```

> **注意：** `CORS_ORIGINS` 必须包含前端地址 `http://localhost:3100`，否则浏览器会拦截跨域请求。

前端配置已在 `web/.env.development` 中预设，无需额外修改：

```ini
VITE_TITLE=GroundRAG Admin
VITE_PORT=3100
VITE_BASE_API=/api/v1
VITE_USE_PROXY=true
```

### 5.3 初始化数据库

```bash
# 应用数据库迁移，创建 SQLite 表结构
uv run aerich upgrade
```

### 5.4 启动后端（端口 8000，热重载）

```bash
# 方式一：Makefile
make dev-api

# 方式二：直接运行
uv run uvicorn app:app --reload --host 127.0.0.1 --port 8000
```

`--reload` 使代码修改后自动重启，无需手动操作。

### 5.5 启动前端（端口 3100，HMR 热更新）

```bash
# 方式一：Makefile
make dev-web

# 方式二：直接运行
cd web && pnpm dev
```

Vue/Vite 的 HMR（热模块替换）使组件修改即时生效，无需刷新浏览器。

### 5.6 访问地址

```
前端页面：  http://localhost:3100
API 文档：  http://localhost:8000/openapi.json
健康检查：  http://localhost:8000/api/v1/health/live
RAG 状态：  http://localhost:8000/api/v1/rag/status
```

### 5.7 前端代理机制

Vite 开发服务器自动将 `/api/v1/*` 请求代理到后端，避免跨域问题：

```
浏览器 :3100  ──→  Vite 代理  ──→  后端 :8000
   (前端)       (web/vite.config.js)   (FastAPI)
```

配置位置：`web/vite.config.js` 中的 `server.proxy` 选项。

### 5.8 调试注意事项

| 场景 | 处理方式 |
|------|----------|
| 修改 Python 代码 | `--reload` 自动重启 |
| 修改 Vue 组件 | Vite HMR 即时生效 |
| 修改 `.env` | 需手动重启后端 |
| 修改 `pyproject.toml` 依赖 | `uv sync` 后重启 |
| 修改 Tortoise ORM 模型 | `aerich migrate && aerich upgrade` |
| RAG 未就绪 | 不影响管理功能，查看 `/api/v1/rag/status` 排查 |

### 5.9 常用命令速查

| 操作 | 命令 |
|------|------|
| 启动后端 | `make dev-api` |
| 启动前端 | `make dev-web` |
| 运行测试 | `make test` |
| 数据库迁移 | `uv run aerich upgrade` |
| 生成迁移文件 | `uv run aerich migrate` |
| 清理本地数据库 | `make clean-db` |
| 创建备份 | `python -m app.commands.backup backup` |
| 构建生产前端 | `make build-web` |
| 生产环境启动 | `docker compose up -d --build` |

---

## 六、生产部署

### 6.1 部署架构

```
浏览器 → Caddy (TLS + 静态资源)
           ├── / → Vue SPA
           └── /api/* → FastAPI (Uvicorn)
                          ├── 管理 API
                          ├── 认证和 RBAC
                          └── RAG API
```

### 6.2 Docker Compose

```bash
# 构建并启动
docker compose up -d --build

# 健康检查
curl http://localhost:8000/api/v1/health/live
curl http://localhost:8000/api/v1/health/ready
```

### 6.3 备份与恢复

```bash
# 创建备份（SQLite + 文档 + 索引 + 缓存 + 追踪）
python -m app.commands.backup backup

# 列出所有备份
python -m app.commands.backup list

# 从备份恢复
python -m app.commands.backup restore data/backups/20250101T120000Z
```

### 6.4 数据持久化

| 卷 | 内容 | 说明 |
|------|------|------|
| `app-data` | SQLite 数据库 | 用户、权限、知识元数据 |
| `rag-documents` | 源文档 | PDF/Word/Excel 等 |
| `rag-indexes` | FAISS 索引 | 向量索引 + BM25 索引 |
| `rag-cache` | 答案缓存 | QA 缓存 |
| `rag-traces` | 追踪日志 | 诊断用 JSONL 追踪 |

---

## 七、API 端点一览

| 方法 | 路径 | 权限 | 说明 |
|------|------|------|------|
| GET | `/api/v1/health/live` | 公开 | 进程存活检查 |
| GET | `/api/v1/health/ready` | 公开 | 数据库 + RAG 就绪检查 |
| GET | `/api/v1/rag/status` | 公开 | RAG 子系统状态 |
| POST | `/api/v1/rag/search` | API 权限 | 知识搜索 |
| POST | `/api/v1/rag/chat` | API 权限 | 智能问答 |
| GET | `/api/v1/rag/knowledge-bases` | API 权限 | 知识库列表 |
| POST | `/api/v1/rag/knowledge-bases` | API 权限 | 创建知识库 |
| GET | `/api/v1/rag/knowledge-bases/{id}` | API 权限 | 知识库详情 |
| PUT | `/api/v1/rag/knowledge-bases/{id}` | API 权限 | 更新知识库 |
| DELETE | `/api/v1/rag/knowledge-bases/{id}` | API 权限 | 删除知识库 |
| GET | `/api/v1/rag/documents` | API 权限 | 文档列表 |
| POST | `/api/v1/rag/documents` | API 权限 | 创建文档记录 |
| GET | `/api/v1/rag/documents/{id}` | API 权限 | 文档详情 |
| PUT | `/api/v1/rag/documents/{id}` | API 权限 | 更新文档 |
| DELETE | `/api/v1/rag/documents/{id}` | API 权限 | 删除文档 |

---

## 八、安全特性

- JWT 令牌认证，可配置过期时间
- 生产环境强制要求强密钥（≥32 字符）
- 密码使用 Argon2 哈希存储
- 无开发模式认证绕过
- 无默认密码
- 非 root 用户运行容器
- Caddy 安全响应头（X-Content-Type-Options、X-Frame-Options、Referrer-Policy）
- CORS 生产环境必须明确配置
- API 权限 + 部门权限双重控制
- 审计日志记录所有管理操作

---

## 九、技术约束

| 约束项 | 值 |
|------|------|
| Python | 3.12 |
| 数据库 | SQLite (WAL 模式) |
| 并发用户 | 1-5 个（首版目标） |
| 向量引擎 | FAISS (IndexFlatIP) |
| 嵌入模型 | BAAI/bge-small-zh-v1.5 |
| 部署方式 | Docker Compose (单机) |
| 不支持 | PostgreSQL/Redis/Celery/K8s（首版排除） |
