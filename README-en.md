# GroundRAG Admin

> An enterprise-grade, **explainable, department-isolated** RAG knowledge platform.  
> Not just another LangChain chatbot wrapper — every answer cites its sources, department permissions span the entire data pipeline, and retrieval quality is measurable.

[中文](./README.md)

---

## ✨ What Makes This Different

Most RAG demos stop at "one global knowledge base + a single Q&A call". GroundRAG targets real enterprise scenarios with three hard things done right:

| Dimension | Approach | Value |
|---|---|---|
| **Explainable** | Shows retrieval sources (doc/score/department) alongside the answer in real time; anti-hallucination prompt enforces `[Doc X]` citations; refuses when nothing relevant is found | Answers are traceable, not a black box |
| **Department-Isolated** | Permissions flow through the entire data chain: file path → metadata → per-department sub-index → cache key | Finance can't retrieve Engineering's docs |
| **Observable** | Self-built full-chain Tracer (per-step timing/tokens/cost for retrieval & generation), P/R/F1 eval samples | Know *why* retrieval is accurate or not |

Retrieval uses a **hybrid + rerank** industrial pipeline: vector recall → BM25 keyword recall → RRF fusion → MMR dedup → bge-reranker precision rerank — not a single vector similarity.

## 🏗️ Architecture

```
┌──────────────── Frontend (Vue 3 + Naive UI) ───────────────────┐
│ Knowledge · Documents · Streaming Chat · Search · Dashboard · Traces │
└───────────────────────────┬─────────────────────────────────────┘
                            │ SSE (streaming chat) + REST
┌───────────────────────────▼─────────────────────────────────────┐
│                       FastAPI Backend                            │
│  ┌─────── RBAC 3-Layer Perms ───────┐  ┌─────── RAG Engine ─────┐ │
│  │ Menu-level (dynamic routes)       │  │ ① Doc parsing/chunking │ │
│  │ Button-level (v-permission)       │  │ ② FAISS vector index   │ │
│  │ API-level (method+path check)     │  │ ③ Hybrid retrieve+rerank│ │
│  └───────────────────────────────────┘  │ ④ LLM generation+cite │ │
│                                         │ ⑤ Cache + Tracer      │ │
│                                         └───────────────────────┘ │
└──────────────┬──────────────────────────────────────┬────────────┘
       ┌───────▼───────┐                      ┌───────▼────────┐
       │ SQLite (WAL)  │                      │ FAISS (local)  │
       │ users/perms/  │                      │ + per-dept     │
       │ logs          │                      │   sub-indexes  │
       └───────────────┘                      └────────────────┘
```

**Zero external middleware**: deliberately no Redis / Postgres / Milvus. SQLite + FAISS + local files are fully embedded — `uv sync` and run. Storage layers use interface abstractions, so migrating to production middleware means swapping one adapter.

## 🚀 Quick Start (3 Steps)

**Prerequisites**: Python 3.12, [uv](https://docs.astral.sh/uv/), Node 20 + pnpm 9.

```sh
# 1. Install dependencies (incl. RAG extras)
uv sync --extra rag
cd web && pnpm install --frozen-lockfile && cd ..

# 2. Init DB + seed data (5 depts / 4 users / 5 knowledge bases / sample docs)
cp .env.example .env          # fill in LLM_API_KEY
uv run aerich upgrade
uv run python -m app.commands.seed_data

# 3. Start (two terminals)
make dev-api                   # FastAPI :8000
make dev-web                   # Vite  :3100  ← open this in browser
```

Open http://localhost:3100, log in with a seed account, then:
1. **Documents** → click "Build Index" (first time only — indexes sample docs into FAISS)
2. **Chat** → ask a question, watch source cards appear first, then the answer streams in token by token
3. **Dashboard** → see retrieval quality (P/R/F1) and query traces

## 🔑 Create an Admin

Seed data ships default accounts (local demo only). For production, always create a strong-password admin via the dedicated command:

```sh
uv run python -m app.commands.create_admin --username owner --email owner@example.com
# Interactive password prompt (min 12 chars)
```

## 🧪 Department Isolation Demo (Key Highlight)

Seed data presets 5 departments. Log in with different accounts and observe **the same question retrieves different results**:

- `admin` (superuser) → full-library retrieval
- `zhangsan` (IT Dept) → only IT + public docs
- `lisi` (Finance Dept) → only Finance + public docs

This isolation is not a frontend filter — it's separated at the **retrieval layer**: each department has its own FAISS sub-index (zero-re-embedding slicing algorithm), and the cache is keyed by a department signature.

## 🛠️ Tech Stack

| Layer | Tech |
|---|---|
| Backend | FastAPI · Tortoise ORM · SQLite (WAL) · aerich · JWT + argon2 |
| RAG | FAISS · bge-small-zh-v1.5 embeddings · bge-reranker · jieba tokenizer · LangChain |
| LLM | Multi-provider factory (zhipu/deepseek/qwen/openai) + fallback chain |
| Frontend | Vue 3 · Vite · Naive UI · Pinia · UnoCSS · vue-i18n (bilingual CN/EN) |
| Deploy | Docker Compose · Caddy (auto HTTPS) · health probes |

## 📂 Project Structure

```
app/
├── api/v1/          # routes (health/base/users/roles/menus/depts/auditlog)
├── core/            # auth, RBAC, audit middleware, exception handling
├── controllers/     # business logic
├── models/          # Tortoise models (admin.py + rag.py)
├── rag/
│   ├── modules/     # RAG engine (prep/index/retrieval/rerank/gen/cache/tracer)
│   ├── services/    # app-layer coordination (runtime/dept_scope/search...)
│   └── api/         # RAG REST + SSE endpoints
├── commands/        # CLI (create_admin/seed_data/backup)
└── settings/        # config

web/src/
├── views/rag/       # RAG pages (knowledge/docs/chat/search/dashboard/traces/status)
├── views/system/    # RBAC admin pages
└── ...
```

Full feature list in [docs/FEATURES.md](./docs/FEATURES.md).

## 🔍 Retrieval Pipeline (Why It's Accurate)

```
User Query
  │
  ├─① Vector recall (bge-small-zh, cosine ≥ 0.3)    ─┐
  ├─② BM25 recall (jieba, pre-registered tech terms) ─┤ wide recall
  ├─③ RRF fusion (k=60, rank-based not score-based)  ─┤
  ├─④ MMR dedup (3-gram Jaccard, λ=0.7)              ─┤
  ├─⑤ bge-reranker (cross-encoder precision)         ─┤
  └─⑥ Threshold filter + Top-K                       ─┘ strict output
       │
       ▼
  Cited generated answer
```

Chinese-specific engineering details: rank_bm25 defaults to whitespace split (useless for Chinese) → must use jieba; tables must never be split mid-row (recall 50%→100% fix); IndexFlatIP + L2 normalization = cosine similarity.

## 📊 Production Deployment

```sh
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export CORS_ORIGINS='["https://admin.example.com"]'
export SITE_ADDRESS='https://admin.example.com'
make up
```

Caddy provides auto-HTTPS, exposes only ports 80/443, FastAPI stays private. Health checks: `/api/v1/health/live` (process), `/api/v1/health/ready` (DB + RAG readiness). Create the first admin as shown in Quick Start after services are healthy.

## 🧰 Development Commands

```sh
make test            # backend tests
make lint            # ruff check
cd web && pnpm test  # frontend tests
cd web && pnpm build # frontend build
make migrate         # generate DB migrations
uv run python -m app.commands.backup   # backup
```

## 📄 Attribution

The management foundation was imported from
[vue-fastapi-admin](https://github.com/mizhexiaoxiao/vue-fastapi-admin). Its upstream
license is preserved in [LICENSE](./LICENSE).
