from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return r'''BEGIN IMMEDIATE;
CREATE TEMP TABLE IF NOT EXISTS "_orphan_guard" ("valid" INTEGER CHECK ("valid" = 1));
DELETE FROM "_orphan_guard";
INSERT INTO "_orphan_guard" ("valid")
SELECT CASE WHEN EXISTS (
    SELECT 1 FROM "user" u LEFT JOIN "dept" d ON d."id" = u."dept_id"
    WHERE u."dept_id" IS NOT NULL AND d."id" IS NULL
) THEN 0 ELSE 1 END;
DROP TABLE "_orphan_guard";

CREATE TEMP TABLE "_user_department_data" AS
SELECT "id" AS "user_id", "dept_id" FROM "user" WHERE "dept_id" IS NOT NULL;
CREATE TEMP TABLE "_user_role_data" AS SELECT "user_id", "role_id" FROM "user_role";
DROP TABLE "user_role";
ALTER TABLE "user" RENAME TO "_user_with_department";
CREATE TABLE "user" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "username" VARCHAR(20) NOT NULL UNIQUE,
    "alias" VARCHAR(30),
    "email" VARCHAR(255) NOT NULL UNIQUE,
    "phone" VARCHAR(20),
    "password" VARCHAR(128),
    "is_active" INT NOT NULL DEFAULT 1,
    "is_superuser" INT NOT NULL DEFAULT 0,
    "last_login" TIMESTAMP
);
INSERT INTO "user" (
    "id", "created_at", "updated_at", "username", "alias", "email", "phone",
    "password", "is_active", "is_superuser", "last_login"
)
SELECT
    "id", "created_at", "updated_at", "username", "alias", "email", "phone",
    "password", "is_active", "is_superuser", "last_login"
FROM "_user_with_department";
DROP TABLE "_user_with_department";
CREATE INDEX "idx_user_created_b19d59" ON "user" ("created_at");
CREATE INDEX "idx_user_updated_dfdb43" ON "user" ("updated_at");
CREATE INDEX "idx_user_usernam_9987ab" ON "user" ("username");
CREATE INDEX "idx_user_alias_6f9868" ON "user" ("alias");
CREATE INDEX "idx_user_email_1b4f1c" ON "user" ("email");
CREATE INDEX "idx_user_phone_4e3ecc" ON "user" ("phone");
CREATE INDEX "idx_user_is_acti_83722a" ON "user" ("is_active");
CREATE INDEX "idx_user_is_supe_b8a218" ON "user" ("is_superuser");
CREATE INDEX "idx_user_last_lo_af118a" ON "user" ("last_login");
CREATE TABLE "user_role" (
    "user_id" BIGINT NOT NULL REFERENCES "user" ("id") ON DELETE CASCADE,
    "role_id" BIGINT NOT NULL REFERENCES "role" ("id") ON DELETE CASCADE
);
CREATE UNIQUE INDEX "uidx_user_role_user_id_d0bad3" ON "user_role" ("user_id", "role_id");
INSERT INTO "user_role" ("user_id", "role_id") SELECT "user_id", "role_id" FROM "_user_role_data";
DROP TABLE "_user_role_data";

CREATE TABLE "user_department" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "user_id" BIGINT NOT NULL REFERENCES "user" ("id") ON DELETE CASCADE,
    "dept_id" BIGINT NOT NULL REFERENCES "dept" ("id") ON DELETE RESTRICT,
    "is_primary" INT NOT NULL DEFAULT 0,
    "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE ("user_id", "dept_id")
);
INSERT INTO "user_department" ("user_id", "dept_id", "is_primary")
SELECT "user_id", "dept_id", 1 FROM "_user_department_data";
DROP TABLE "_user_department_data";

CREATE TABLE "knowledge_base" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "name" VARCHAR(128) NOT NULL,
    "description" TEXT,
    "is_enabled" INT NOT NULL DEFAULT 1,
    "active_index_version" VARCHAR(128),
    "last_indexed_at" TIMESTAMP,
    "is_deleted" INT NOT NULL DEFAULT 0,
    "deleted_at" TIMESTAMP,
    "deleted_by_id" BIGINT REFERENCES "user" ("id") ON DELETE SET NULL
);
CREATE TABLE "knowledge_base_department" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "knowledge_base_id" BIGINT NOT NULL REFERENCES "knowledge_base" ("id") ON DELETE CASCADE,
    "dept_id" BIGINT NOT NULL REFERENCES "dept" ("id") ON DELETE RESTRICT,
    "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE ("knowledge_base_id", "dept_id")
);
CREATE TABLE "knowledge_document" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updated_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "knowledge_base_id" BIGINT NOT NULL REFERENCES "knowledge_base" ("id") ON DELETE RESTRICT,
    "dept_id" BIGINT NOT NULL REFERENCES "dept" ("id") ON DELETE RESTRICT,
    "original_filename" VARCHAR(255) NOT NULL,
    "storage_key" VARCHAR(512) NOT NULL UNIQUE,
    "media_type" VARCHAR(128) NOT NULL,
    "byte_size" BIGINT NOT NULL,
    "sha256" VARCHAR(64) NOT NULL,
    "status" VARCHAR(14) NOT NULL DEFAULT 'pending_upload',
    "error_summary" VARCHAR(512),
    "is_deleted" INT NOT NULL DEFAULT 0,
    "deleted_at" TIMESTAMP,
    "deleted_by_id" BIGINT REFERENCES "user" ("id") ON DELETE SET NULL
);
CREATE TABLE "index_job" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "knowledge_base_id" BIGINT NOT NULL REFERENCES "knowledge_base" ("id") ON DELETE RESTRICT,
    "requested_by_id" BIGINT NOT NULL REFERENCES "user" ("id") ON DELETE RESTRICT,
    "state" VARCHAR(9) NOT NULL DEFAULT 'queued',
    "target_index_version" VARCHAR(128) NOT NULL,
    "total_items" INT NOT NULL DEFAULT 0 CHECK ("total_items" >= 0),
    "completed_items" INT NOT NULL DEFAULT 0 CHECK ("completed_items" >= 0),
    "failed_items" INT NOT NULL DEFAULT 0 CHECK ("failed_items" >= 0),
    "error_summary" VARCHAR(512),
    "queued_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "started_at" TIMESTAMP,
    "completed_at" TIMESTAMP
);
CREATE TABLE "rag_query_log" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "user_id" BIGINT NOT NULL REFERENCES "user" ("id") ON DELETE RESTRICT,
    "knowledge_base_id" BIGINT REFERENCES "knowledge_base" ("id") ON DELETE SET NULL,
    "trace_id" VARCHAR(64) NOT NULL UNIQUE,
    "question_hash" VARCHAR(64) NOT NULL,
    "question_summary" VARCHAR(256) NOT NULL,
    "duration_ms" INT NOT NULL DEFAULT 0 CHECK ("duration_ms" >= 0),
    "input_tokens" INT NOT NULL DEFAULT 0 CHECK ("input_tokens" >= 0),
    "output_tokens" INT NOT NULL DEFAULT 0 CHECK ("output_tokens" >= 0),
    "estimated_cost" VARCHAR(40) NOT NULL DEFAULT '0',
    "source_hit_count" INT NOT NULL DEFAULT 0 CHECK ("source_hit_count" >= 0),
    "status" VARCHAR(9) NOT NULL,
    "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE "rag_query_log_department" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "query_log_id" BIGINT NOT NULL REFERENCES "rag_query_log" ("id") ON DELETE CASCADE,
    "dept_id" BIGINT NOT NULL REFERENCES "dept" ("id") ON DELETE RESTRICT,
    UNIQUE ("query_log_id", "dept_id")
);

CREATE UNIQUE INDEX "uidx_user_one_primary_department"
ON "user_department" ("user_id") WHERE "is_primary" = 1;
CREATE UNIQUE INDEX "uidx_active_document_content"
ON "knowledge_document" ("knowledge_base_id", "dept_id", "sha256") WHERE "is_deleted" = 0;

CREATE TEMP TABLE "_api_role_map" AS
SELECT DISTINCT ra."role_id", keep."keep_id" AS "api_id"
FROM "role_api" ra
JOIN "api" duplicate ON duplicate."id" = ra."api_id"
JOIN (
    SELECT "method", "path", MIN("id") AS "keep_id" FROM "api" GROUP BY "method", "path"
) keep ON keep."method" = duplicate."method" AND keep."path" = duplicate."path";
DELETE FROM "role_api";
INSERT INTO "role_api" ("role_id", "api_id") SELECT "role_id", "api_id" FROM "_api_role_map";
DROP TABLE "_api_role_map";
DELETE FROM "api" WHERE "id" NOT IN (SELECT MIN("id") FROM "api" GROUP BY "method", "path");
CREATE UNIQUE INDEX "uidx_api_method_path" ON "api" ("method", "path");'''


async def downgrade(db: BaseDBAsyncClient) -> str:
    raise RuntimeError("RAG metadata migration downgrade is lossy and is intentionally unsupported")
