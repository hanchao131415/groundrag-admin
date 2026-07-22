# Index Freshness Reminder Design

## Goal

Make it obvious whether the currently served RAG index includes the latest document changes. Document mutations only mark the index as stale; administrators continue to start builds manually.

## State Model

The status API exposes one derived `index_freshness` value:

- `current`: a validated manifest exists and no active document or index configuration changed after it was created.
- `stale`: the existing index remains usable, but document metadata or index configuration is newer than its manifest.
- `building`: an index build is currently running.
- `failed`: the latest build failed; the previous published index remains usable when available.
- `missing`: no validated published index exists.

Readiness and freshness remain separate. `ready=true` with `index_freshness=stale` is valid because queries may continue using the last successfully published index.

## Source Of Truth

Use the published version's `manifest.json` rather than an in-memory dirty flag. The manifest already persists:

- build ID and creation time;
- corpus hash and document count;
- embedding model and index configuration hash.

The status service compares the manifest against active `KnowledgeDocument` rows and the current index configuration:

1. Find the latest `updated_at` among non-deleted documents.
2. Count non-deleted documents changed after `manifest.created_at`.
3. Compare the current configuration fingerprint with `manifest.config_hash`.
4. Treat a missing or unreadable manifest as `missing`, never as current.

This survives process restarts and requires no database migration. Upload, update, and soft delete already update document timestamps. Direct filesystem changes outside the document API are unsupported; administrators should manage documents through the application.

## API Contract

`GET /api/v1/rag/status` keeps all existing fields and adds:

- `index_freshness`: `current | stale | building | failed | missing`;
- `needs_rebuild`: boolean convenience field;
- `pending_document_changes`: number of active or deleted document changes after the published manifest;
- `latest_document_change_at`: ISO timestamp or empty string;
- `last_indexed_at`: manifest creation timestamp or empty string;
- `freshness_reasons`: stable reason codes such as `DOCUMENTS_CHANGED`, `CONFIG_CHANGED`, `INDEX_MISSING`, and `BUILD_FAILED`.

The response remains successful if freshness evaluation cannot read the database. It reports `stale`, includes `FRESHNESS_CHECK_FAILED`, and logs the internal exception without exposing sensitive details.

## User Interface

Both RAG Status and Document Management show the same compact status alert:

- green: index is current;
- yellow: changes are waiting for a manual build;
- blue: build in progress, including the existing build stage;
- red: latest build failed;
- yellow onboarding state: no index has been built.

The stale alert shows pending change count and latest change time. Upload or delete success refreshes the alert immediately. A successful build refreshes it to current. The build command remains manual and uses the existing endpoint.

Only users with `post/api/v1/rag/index/build` permission see the build action. Ordinary users may see a non-blocking stale notice but cannot trigger a build.

All new visible text uses vue-i18n keys added to both `web/i18n/messages/cn.json` and `en.json`; no new Chinese or English literals are embedded in Vue templates.

## Concurrency And Failure Handling

- Existing single-build exclusion remains authoritative.
- Status polling is read-only and does not block or start a build.
- A failed replacement build does not invalidate the last published index.
- During a build, `building` takes precedence over stale/current.
- After failure, `failed` takes precedence and the response still reports whether an older index is loaded.
- After success, the new manifest is published atomically and freshness becomes current on the next poll.

## Testing

Backend tests cover current, stale after upload/update/delete, configuration changes, missing manifests, build-in-progress precedence, build failure, and database-check degradation.

Frontend tests cover status-to-alert mapping, bilingual labels, permission-gated build controls, and refresh after document mutations. Final verification includes the full backend suite, Ruff, frontend tests/build, and browser checks on the RAG Status and Document Management pages.

## Out Of Scope

- Automatic or delayed index builds.
- Build progress percentages; stages are shown because the current pipeline does not expose reliable item-level progress.
- Index build history UI.
- Detecting files manually copied into `data/docs/` outside the application.

