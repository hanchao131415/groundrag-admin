# RAG Cache Warmup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the admin API start immediately while RAG warms in the background, reuse local model/index/query caches, and fix the verified RBAC, menu, mobile, and branding issues.

**Architecture:** Keep one FastAPI process. A tracked lifespan task runs synchronous ML initialization in a worker thread and publishes phase/error timing through the existing RAG status model. Add a cache-backend adapter with memory L1 and diskcache L2; keep Hugging Face and FAISS as file-backed model/index stores. Make menu seeding idempotent and reconcile ordinary-user grants by role name.

**Tech Stack:** FastAPI lifespan, asyncio, Tortoise/SQLite, Hugging Face, FAISS, `diskcache`, Vue 3/Naive UI, vue-i18n, pytest, Vitest.

---

### Task 1: Add failing cache and lifecycle tests

**Files:**
- Create: `tests/test_rag_cache_backend.py`
- Modify: `tests/test_rag_runtime.py`

- [ ] **Step 1: Write cache contract tests**

Test that cache keys differ by permission signature/index version, expired entries miss, and a disk backend can be opened in a temporary directory.

- [ ] **Step 2: Write lifecycle tests**

Test that two concurrent `initialize()` calls share one in-flight operation, phase changes are observable, and a deliberately blocking initializer is executed through `asyncio.to_thread` without blocking a health coroutine.

- [ ] **Step 3: Run the focused tests**

Run: `uv run pytest tests/test_rag_cache_backend.py tests/test_rag_runtime.py -q`

Expected: FAIL because the phase model, task sharing, and disk backend contract are not implemented.

### Task 2: Implement local L1/L2 cache

**Files:**
- Create: `app/rag/services/cache_backend.py` adapter additions or `app/rag/services/disk_cache_backend.py`
- Modify: `app/rag/services/rag_runtime.py`
- Modify: `app/rag/modules/config.py`
- Modify: `pyproject.toml`
- Modify: `uv.lock`
- Test: `tests/test_rag_cache_backend.py`

- [ ] **Step 1: Add `diskcache` with uv**

Run `uv add "diskcache>=5.6,<6"`; keep it optional at runtime by catching import failure and falling back to L1.

- [ ] **Step 2: Implement the adapter**

Expose `get`, `put`, `delete`, `clear_namespace`, and `close`. Store JSON-serializable values with TTL and size limits. Never include raw user tokens in keys.

- [ ] **Step 3: Add configuration**

Add `RAG_CACHE_DIR`, `RAG_MODEL_CACHE_DIR`, and `RAG_DISK_CACHE_SIZE_MB` settings with defaults under `data/`. Add `cache_key()` that includes permission signature, index version, model fingerprint, request kind, and normalized input.

- [ ] **Step 4: Make cache failures non-fatal**

If `diskcache` cannot open or write, log a warning and continue using the existing bounded memory cache.

- [ ] **Step 5: Run focused tests**

Run: `uv run pytest tests/test_rag_cache_backend.py -q`

Expected: PASS.

### Task 3: Make RAG initialization genuinely non-blocking

**Files:**
- Modify: `app/rag/services/rag_runtime.py`
- Modify: `app/__init__.py`
- Modify: `app/rag/modules/index_construction.py`
- Modify: `app/rag/modules/reranker.py`
- Modify: `app/rag/modules/config.py`
- Test: `tests/test_rag_runtime.py`

- [ ] **Step 1: Add phase/timing state**

Extend the status object with `phase`, `phase_started_at`, `phase_durations_ms`, `warmup_started_at`, and `warmup_finished_at`, preserving existing `ready`, `index_loaded`, and `errors` fields.

- [ ] **Step 2: Add a single-flight initializer**

Guard initialization with an asyncio task reference. Repeated calls await the same task; completed tasks may be retried only after an explicit reset.

- [ ] **Step 3: Move blocking work off the event loop**

Keep the public async initializer but run the synchronous phase pipeline inside `await asyncio.to_thread(...)`. Do not hold an asyncio lock around model loading.

- [ ] **Step 4: Configure model cache directories**

Pass the configured cache directory to Hugging Face embedding/tokenizer/model constructors. Preserve online first-run downloads and allow local reuse on later runs; do not serialize live Torch objects.

- [ ] **Step 5: Track and cancel the lifespan task**

Store the task created by lifespan, add a done callback that logs failures, and cancel/await it during shutdown without delaying normal startup.

- [ ] **Step 6: Run lifecycle tests**

Run: `uv run pytest tests/test_rag_runtime.py -q`

Expected: PASS, including a health coroutine completing while warmup is blocked.

### Task 4: Make menu seeding and ordinary-user grants idempotent

**Files:**
- Modify: `app/commands/seed_data.py`
- Modify: `app/commands/seed_rag_menus.py`
- Modify: `app/core/init_app.py` or the existing role/menu initialization module
- Test: `tests/test_menu_seeding.py`, `tests/test_auth.py`

- [ ] **Step 1: Add regression tests**

Test seeding against a database with existing users still inserts missing RAG menus/APIs and grants; test ordinary users cannot access system-management and write/index APIs while retaining RAG read/chat APIs.

- [ ] **Step 2: Remove early-return coupling**

Keep base-user seeding idempotent, but always run a separate menu/API reconciliation path after it. Existing RAG parent menus must not skip missing child permissions or role grants.

- [ ] **Step 3: Reconcile by stable names/paths**

Resolve role/menu/API rows by unique name/path/method, not fixed numeric IDs. Use insert-if-missing and delete only grants explicitly outside the ordinary-user allowlist.

- [ ] **Step 4: Run permission tests**

Run: `uv run pytest tests/test_menu_seeding.py tests/test_auth.py -q`

Expected: PASS.

### Task 5: Update status UX and mobile layout

**Files:**
- Modify: `web/src/api/rag.js`
- Modify: `web/src/views/rag/status/index.vue`
- Modify: `web/src/views/rag/chat/index.vue`
- Modify: `web/src/views/rag/search/index.vue`
- Modify: relevant user-management view and department filter component
- Modify: `web/i18n/messages/cn.json`
- Modify: `web/i18n/messages/en.json`
- Test: `web/src/utils/__tests__/rag-status.spec.js` or a focused component test

- [ ] **Step 1: Add i18n/status tests**

Test phase-to-label mapping and that chat/search submission is disabled while `phase !== ready`.

- [ ] **Step 2: Render warmup state**

Poll the status endpoint with cleanup on deactivation/unmount; show phase, elapsed time, degraded errors, and retry state in both languages.

- [ ] **Step 3: Gate RAG actions**

Disable submit buttons while warming and show a non-blocking explanation; re-enable automatically when ready.

- [ ] **Step 4: Fix mobile department filtering**

At mobile breakpoints, collapse the department panel and expose it through a drawer/filter button. Ensure the data table has a bounded horizontal scroll container.

- [ ] **Step 5: Replace template copy**

Move app title, login placeholders, and workbench card text to both locale files; remove hard-coded template strings from `.vue` files.

- [ ] **Step 6: Run frontend tests/build**

Run: `cd web && pnpm test && pnpm build`

Expected: PASS and a successful Vite production build.

### Task 6: Integrate query cache and invalidate safely

**Files:**
- Modify: `app/rag/services/search.py`
- Modify: `app/rag/services/rag_runtime.py`
- Modify: index/document mutation services
- Test: `tests/test_rag_api.py`, `tests/test_rag_index_lifecycle.py`

- [ ] **Step 1: Add cache-hit/miss tests**

Test that repeated authorized searches hit L1/L2, different department scopes miss, and index rebuild invalidates old entries.

- [ ] **Step 2: Apply cache-aside flow**

Read L1, then L2, then execute retrieval/LLM; write successful serializable responses to both layers with bounded TTL.

- [ ] **Step 3: Add invalidation hooks**

Invalidate by index namespace after document mutations/rebuild and by permission namespace after department membership changes.

- [ ] **Step 4: Run RAG tests**

Run: `uv run pytest tests/test_rag_api.py tests/test_rag_index_lifecycle.py -q`

Expected: PASS.

### Task 7: Full verification and browser QA

**Files:**
- No new production files.

- [ ] **Step 1: Run backend suite and lint**

Run: `uv run pytest -q` and `uv run ruff check ./app`.

- [ ] **Step 2: Run frontend suite/build**

Run: `cd web && pnpm test && pnpm lint && pnpm build`.

- [ ] **Step 3: Verify real startup behavior**

Start API and Vite, measure `/health/live` during warmup, log in as `zhangsan`, confirm only allowed menus appear, confirm RAG status transitions to ready, and exercise one search.

- [ ] **Step 4: Verify responsive behavior**

Use the browser at desktop and `390x844`; confirm no blank shell, no console errors, no mobile panel overlap, and disabled-then-enabled RAG actions.

- [ ] **Step 5: Commit each completed task**

Use focused commits such as `test: cover rag warmup`, `feat: add disk cache backend`, `feat: warm rag off event loop`, `fix: reconcile normal-user permissions`, and `fix: polish rag loading and mobile layout`.
