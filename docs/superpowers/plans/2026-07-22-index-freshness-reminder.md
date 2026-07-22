# Index Freshness Reminder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show administrators whether the served RAG index includes the latest document and configuration changes, while keeping index builds manual.

**Architecture:** Derive freshness from the published `IndexManifest`, active document timestamps, and the current index configuration fingerprint. Expose stable status fields through the existing status endpoint and render one reusable bilingual alert on the RAG Status and Document Management pages.

**Tech Stack:** FastAPI, Tortoise ORM, FAISS manifest files, pytest, Vue 3, Naive UI, vue-i18n, Vitest.

---

### Task 1: Add the backend freshness evaluator

**Files:**
- Create: `app/rag/services/index_freshness.py`
- Create: `tests/test_index_freshness.py`

- [ ] **Step 1: Write failing evaluator tests**

Create tests for `IndexFreshnessEvaluator.evaluate()` using real `IndexManifest` values and small document-state inputs. Cover `current`, documents newer than the manifest, configuration mismatch, missing manifest, building precedence, failed precedence, and check failure degradation.

```python
def test_document_change_after_manifest_is_stale():
    result = IndexFreshnessEvaluator.evaluate(
        manifest=_manifest(created_at="2026-07-22T08:00:00+00:00"),
        latest_document_change_at="2026-07-22T09:00:00+00:00",
        pending_document_changes=2,
        current_config_hash="cfg-1",
        build_state="idle",
    )
    assert result.index_freshness == "stale"
    assert result.needs_rebuild is True
    assert result.freshness_reasons == ["DOCUMENTS_CHANGED"]
```

- [ ] **Step 2: Run tests and verify RED**

Run: `uv run pytest tests/test_index_freshness.py -q`

Expected: collection fails because `app.rag.services.index_freshness` does not exist.

- [ ] **Step 3: Implement the pure evaluator**

Add frozen `IndexFreshnessResult` and a pure evaluator. Precedence must be `building`, `failed`, `missing`, then stale reasons, then `current`. A failed freshness check returns stale with `FRESHNESS_CHECK_FAILED`.

```python
@dataclass(frozen=True)
class IndexFreshnessResult:
    index_freshness: str
    needs_rebuild: bool
    freshness_reasons: tuple[str, ...]


class IndexFreshnessEvaluator:
    @staticmethod
    def evaluate(*, manifest, pending_document_changes, current_config_hash, build_state, check_failed=False):
        if build_state == "building":
            return IndexFreshnessResult("building", False, ())
        if build_state == "failed":
            return IndexFreshnessResult("failed", True, ("BUILD_FAILED",))
        if manifest is None:
            return IndexFreshnessResult("missing", True, ("INDEX_MISSING",))
        reasons = []
        if pending_document_changes:
            reasons.append("DOCUMENTS_CHANGED")
        if manifest.config_hash != current_config_hash:
            reasons.append("CONFIG_CHANGED")
        if check_failed:
            reasons.append("FRESHNESS_CHECK_FAILED")
        return IndexFreshnessResult("stale", True, tuple(reasons)) if reasons else IndexFreshnessResult("current", False, ())
```

- [ ] **Step 4: Run evaluator tests and verify GREEN**

Run: `uv run pytest tests/test_index_freshness.py -q`

Expected: all evaluator tests pass.

- [ ] **Step 5: Commit**

```powershell
git add -- app/rag/services/index_freshness.py tests/test_index_freshness.py
git commit -m "feat: derive rag index freshness"
```

### Task 2: Expose persistent freshness through the status API

**Files:**
- Modify: `app/rag/services/rag_runtime.py`
- Modify: `app/rag/api/status.py`
- Modify: `tests/test_rag_api.py`
- Modify: `tests/test_rag_runtime.py`

- [ ] **Step 1: Write failing status contract tests**

Add an async test that creates document rows on both sides of a manifest timestamp and asserts the status payload contains:

```python
assert payload["index_freshness"] == "stale"
assert payload["needs_rebuild"] is True
assert payload["pending_document_changes"] == 1
assert payload["latest_document_change_at"]
assert payload["last_indexed_at"] == manifest.created_at
assert payload["freshness_reasons"] == ["DOCUMENTS_CHANGED"]
```

Also test an unreadable database freshness query returns `FRESHNESS_CHECK_FAILED` without changing the endpoint to HTTP 500.

- [ ] **Step 2: Run tests and verify RED**

Run: `uv run pytest tests/test_rag_api.py tests/test_rag_runtime.py -q`

Expected: assertions fail because freshness fields are absent.

- [ ] **Step 3: Add an async runtime status method**

Keep the existing synchronous `status` property for internal readiness. Add `async def status_with_freshness()` that captures the current snapshot manifest, queries document timestamps/counts through Tortoise, computes `_compute_config_hash(self._config)`, and merges the evaluator result into a dictionary. Count both active rows updated after the manifest and soft-deleted rows whose `updated_at` is newer, because deletions must make the index stale.

```python
async def status_with_freshness(self) -> dict[str, Any]:
    status = asdict(self.status)
    manifest = getattr(self._snapshot, "manifest", None)
    # Query latest change and count after manifest.created_at.
    result = IndexFreshnessEvaluator.evaluate(...)
    return {**status, **asdict(result), ...}
```

Catch database/read errors, log them, and return a stale result with `FRESHNESS_CHECK_FAILED`.

- [ ] **Step 4: Update the API without breaking existing fields**

Change `rag_status()` to await `rag_runtime.status_with_freshness()` and pass the complete result to `Success(data=...)`. Keep `ready`, `index_loaded`, build fields, warmup phase fields, and errors.

- [ ] **Step 5: Run backend contract tests and verify GREEN**

Run: `uv run pytest tests/test_index_freshness.py tests/test_rag_api.py tests/test_rag_runtime.py -q`

Expected: all selected tests pass.

- [ ] **Step 6: Commit**

```powershell
git add -- app/rag/services/rag_runtime.py app/rag/api/status.py tests/test_rag_api.py tests/test_rag_runtime.py
git commit -m "feat: report persistent index freshness"
```

### Task 3: Add a reusable bilingual freshness alert

**Files:**
- Create: `web/src/components/rag/IndexFreshnessAlert.vue`
- Create: `web/src/utils/rag-freshness.js`
- Create: `web/src/utils/__tests__/rag-freshness.spec.js`
- Modify: `web/i18n/messages/cn.json`
- Modify: `web/i18n/messages/en.json`
- Modify: `web/src/views/rag/status/index.vue`
- Modify: `web/src/views/rag/documents/index.vue`

- [ ] **Step 1: Write failing frontend mapping tests**

Test one pure mapper so component rendering remains small:

```javascript
expect(freshnessAlert({ index_freshness: 'stale', pending_document_changes: 2 })).toEqual({
  type: 'warning',
  titleKey: 'views.rag.freshness.stale_title',
  detailKey: 'views.rag.freshness.stale_detail',
})
```

Cover `current`, `stale`, `building`, `failed`, and `missing`.

- [ ] **Step 2: Run the test and verify RED**

Run: `cd web && pnpm test -- rag-freshness.spec.js`

Expected: FAIL because the mapper module does not exist.

- [ ] **Step 3: Implement the mapper and component**

Create `freshnessAlert(status)` returning Naive UI alert type and i18n keys. Create `IndexFreshnessAlert.vue` with `status`, `showBuildAction`, and `building` props plus a `build` event. Render pending count, latest change, last indexed time, build stage, or last error according to state.

- [ ] **Step 4: Add complete Chinese and English messages**

Add the same key structure to both locale files:

```json
"rag": {
  "freshness": {
    "current_title": "索引已是最新",
    "stale_title": "有文档变更，索引待更新",
    "building_title": "正在构建索引",
    "failed_title": "索引构建失败",
    "missing_title": "尚未构建索引",
    "build_action": "构建索引"
  }
}
```

The English file uses equivalent English values and identical keys.

- [ ] **Step 5: Integrate both pages**

Use the shared component on Status and Document Management. Refresh freshness after upload, delete, and successful build. Add `v-permission="'post/api/v1/rag/index/build'"` to every build action, including the Status page. Remove duplicate hard-coded freshness messages touched by this change and use `t()`/`$t()`.

- [ ] **Step 6: Run frontend tests and build**

Run: `cd web && pnpm test && pnpm build`

Expected: all tests pass and Vite exits with code 0.

- [ ] **Step 7: Commit**

```powershell
git add -- web/src/components/rag/IndexFreshnessAlert.vue web/src/utils/rag-freshness.js web/src/utils/__tests__/rag-freshness.spec.js web/i18n/messages/cn.json web/i18n/messages/en.json web/src/views/rag/status/index.vue web/src/views/rag/documents/index.vue
git commit -m "feat: show index freshness reminders"
```

### Task 4: Full verification and browser acceptance

**Files:**
- No new production files.

- [ ] **Step 1: Run backend verification**

Run: `uv run pytest -q`

Expected: all backend tests pass.

Run: `uv run ruff check ./app`

Expected: `All checks passed!`

- [ ] **Step 2: Run frontend verification**

Run: `cd web && pnpm test && pnpm lint && pnpm build`

Expected: tests, lint, and production build all exit with code 0.

- [ ] **Step 3: Verify stale-to-current flow in the browser**

Start API and Vite with `make dev-api` and `make dev-web`. As an administrator:

1. Open RAG Status and confirm the current/missing state is visible.
2. Upload one document and confirm Document Management changes to stale without starting a build.
3. Open RAG Status and confirm the same pending count and latest-change timestamp.
4. Build the index and observe `building` stage polling.
5. Confirm both pages become current after success.
6. Confirm the browser console has no errors.

- [ ] **Step 4: Verify ordinary-user behavior**

Log in as `zhangsan`. Confirm a stale notice may be visible, but upload/delete/build actions are absent and direct build API access returns 403.

- [ ] **Step 5: Check responsive layout**

At `390x844`, confirm the alert wraps cleanly, the action does not overlap text, and neither page causes incoherent horizontal overflow.

- [ ] **Step 6: Final diff check and commit any verification-only fixes**

Run: `git diff --check`

Expected: no whitespace errors. Commit only focused fixes made during acceptance; do not stage unrelated pre-existing worktree changes.

