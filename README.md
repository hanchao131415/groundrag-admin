# GroundRAG Admin

> 企业级、部门隔离的**可解释 RAG** 知识管理平台。  
> 不是又一个 LangChain chatbot 套壳 —— 每个答案都带检索来源、部门权限贯穿全链、检索质量可量化。

[English](./README-en.md)

---

## ✨ 这个项目有什么不同

市面上的 RAG demo 大多止步于"全局一个知识库 + 一次问答"。GroundRAG 针对企业真实场景做了三件难而正确的事:

| 维度 | 做法 | 价值 |
|---|---|---|
| **可解释** | 回答旁实时展示检索来源(文档/分数/部门),反幻觉 prompt 强制引用 `[文档X]`,找不到就拒答 | 答案可追溯,不是黑盒 |
| **部门隔离** | 从文件路径 → 元数据 → 部门子索引 → 缓存键,权限贯穿数据全链路 | 财务部问不到工程部的文档 |
| **可观测** | 自建全链路 Tracer(检索/生成逐步骤计时+token+成本),P/R/F1 评测样本 | 知道检索为什么准/不准 |

检索采用**混合检索 + 重排**的工业级方案:向量召回 → BM25 关键词召回 → RRF 融合 → MMR 去重 → bge-reranker 精排,而非单一向量相似度。

## 🏗️ 架构

```
┌─────────────────── 前端 (Vue 3 + Naive UI) ───────────────────┐
│  知识库管理 · 文档上传 · 流式问答 · 知识搜索 · 统计仪表板 · 追踪 │
└───────────────────────────┬───────────────────────────────────┘
                            │ SSE (流式问答) + REST
┌───────────────────────────▼───────────────────────────────────┐
│                      FastAPI 后端                              │
│  ┌───────── RBAC 三层权限 ─────────┐  ┌───── RAG 引擎 ─────┐  │
│  │ 菜单级(动态路由)                │  │ ① 文档解析/切分     │  │
│  │ 按钮级(v-permission 指令)      │  │ ② FAISS 向量索引    │  │
│  │ API 级(method+path 校验)      │  │ ③ 混合检索 + 重排   │  │
│  └─────────────────────────────────┘  │ ④ LLM 生成 + 引用   │  │
│                                       │ ⑤ 缓存 + Tracer     │  │
│                                       └─────────────────────┘  │
└──────────────┬──────────────────────────────────┬──────────────┘
       ┌───────▼───────┐                  ┌───────▼────────┐
       │ SQLite (WAL)  │                  │ FAISS (本地文件)│
       │ 用户/权限/日志 │                  │  + 部门子索引   │
       └───────────────┘                  └────────────────┘
```

**零外部中间件**:故意不引入 Redis / Postgres / Milvus。SQLite + FAISS + 本地文件全部内嵌,`uv sync` 即可跑,但存储层用接口抽象,迁移到生产中间件只需改适配器。

## 🚀 3 步跑起来

**前置**:Python 3.12、[uv](https://docs.astral.sh/uv/)、Node 20 + pnpm 9。

```sh
# 1. 安装依赖(含 RAG 可选组)
uv sync --extra rag
cd web && pnpm install --frozen-lockfile && cd ..

# 2. 初始化数据库 + 种子数据(5 部门 / 4 用户 / 5 知识库 / 示例文档)
cp .env.example .env          # 按需填 LLM_API_KEY
uv run aerich upgrade
uv run python -m app.commands.seed_data

# 3. 启动(分两个终端)
make dev-api                   # FastAPI :8000
make dev-web                   # Vite  :3100  ← 浏览器打开这个
```

打开 http://localhost:3100,用种子账号登录后:
1. **文档管理** → 点"构建索引"(首次需要,把示例文档建成向量索引)
2. **智能问答** → 提问,观察检索来源卡片先出现、回答逐字流入
3. **统计仪表板** → 看检索质量(P/R/F1)和查询追踪

## 🔑 创建管理员

种子数据带默认账号(仅用于本地演示)。生产环境务必用专用命令创建强密码管理员:

```sh
uv run python -m app.commands.create_admin --username owner --email owner@example.com
# 交互式输入密码(至少 12 位)
```

## 🧪 部门隔离演示(核心亮点)

种子数据预设了 5 个部门。用不同账号登录,观察**同一个问题检索到不同结果**:

- `admin`(超管)→ 全库检索
- `zhangsan`(IT部)→ 只能看到 IT + 公共文档
- `lisi`(财务部)→ 只能看到财务 + 公共文档

这隔离不是前端过滤,而是**检索层面**就分开 —— 每个部门有独立的 FAISS 子索引(零重复嵌入切片算法),缓存也按部门签名隔离。

## 🛠️ 技术栈

| 层 | 技术 |
|---|---|
| 后端 | FastAPI · Tortoise ORM · SQLite(WAL) · aerich · JWT + argon2 |
| RAG | FAISS · bge-small-zh-v1.5 嵌入 · bge-reranker 重排 · jieba 分词 · LangChain |
| LLM | 多供应商工厂(zhipu/deepseek/qwen/openai)+ 故障转移链 |
| 前端 | Vue 3 · Vite · Naive UI · Pinia · UnoCSS · vue-i18n(中英双语) |
| 部署 | Docker Compose · Caddy(自动 HTTPS)· 健康探针 |

## 📂 项目结构

```
app/
├── api/v1/          # 路由层(health/base/users/roles/menus/depts/auditlog)
├── core/            # 认证、RBAC、审计中间件、异常处理
├── controllers/     # 业务逻辑
├── models/          # Tortoise 模型(admin.py + rag.py)
├── rag/
│   ├── modules/     # RAG 引擎(数据预处理/索引/检索/重排/生成/缓存/Tracer)
│   ├── services/    # 应用层协调(rag_runtime/department_scope/search...)
│   └── api/         # RAG REST + SSE 端点
├── commands/        # CLI(create_admin/seed_data/backup)
└── settings/        # 配置

web/src/
├── views/rag/       # RAG 页面(知识库/文档/问答/搜索/仪表板/追踪/状态)
├── views/system/    # RBAC 管理页面
└── ...
```

详细功能清单见 [docs/FEATURES.md](./docs/FEATURES.md)。

## 🔍 检索管线(为什么准)

```
用户问题
  │
  ├─① 向量召回 (bge-small-zh, cosine ≥ 0.3)     ─┐
  ├─② BM25 召回 (jieba 分词, 技术术语预注册)    ─┤ 宽进
  ├─③ RRF 融合 (k=60, 按排名而非分数融合)       ─┤
  ├─④ MMR 去重 (3-gram Jaccard, λ=0.7)          ─┤
  ├─⑤ bge-reranker 精排 (cross-encoder)         ─┤
  └─⑥ 阈值过滤 + Top-K                          ─┘ 严出
       │
       ▼
  带引用的生成回答
```

中文场景的关键工程细节:rank_bm25 默认按空格分词对中文无效 → 必须 jieba;表格不能被切分(否则召回率 50%→100% 的修复);IndexFlatIP 配 L2 归一化 = 余弦相似度。

## 📊 生产部署

```sh
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export CORS_ORIGINS='["https://admin.example.com"]'
export SITE_ADDRESS='https://admin.example.com'
make up
```

Caddy 自动 HTTPS,只暴露 80/443,FastAPI 私有。健康检查:`/api/v1/health/live`(进程)、`/api/v1/health/ready`(DB+RAG 就绪)。详见上方"3 步跑起来"创建首个管理员。

## 🧰 开发命令

```sh
make test          # 后端测试
make lint          # ruff 检查
cd web && pnpm test   # 前端测试
cd web && pnpm build  # 前端构建
make migrate       # 生成数据库迁移
uv run python -m app.commands.backup   # 备份
```

## 📄 致谢

管理后台基础源自 [vue-fastapi-admin](https://github.com/mizhexiaoxiao/vue-fastapi-admin),上游 License 保留于 [LICENSE](./LICENSE)。
