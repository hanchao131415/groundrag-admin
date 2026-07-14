import asyncio
import importlib.util
import sqlite3
from pathlib import Path

import pytest


MIGRATION = Path("migrations/models/1_20260714090000_rag_metadata.py")


def load_migration():
    spec = importlib.util.spec_from_file_location("rag_metadata_migration", MIGRATION)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def foundation_database(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE dept (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE user (
            id INTEGER PRIMARY KEY,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            username TEXT NOT NULL,
            alias TEXT,
            email TEXT NOT NULL,
            phone TEXT,
            password TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            is_superuser INTEGER NOT NULL DEFAULT 0,
            last_login TIMESTAMP,
            dept_id INTEGER
        );
        CREATE INDEX idx_user_dept_id_d4490b ON user(dept_id);
        CREATE TABLE role (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
        CREATE TABLE user_role (
            user_id INTEGER NOT NULL REFERENCES user(id) ON DELETE CASCADE,
            role_id INTEGER NOT NULL REFERENCES role(id) ON DELETE CASCADE
        );
        CREATE TABLE api (id INTEGER PRIMARY KEY, method TEXT NOT NULL, path TEXT NOT NULL);
        CREATE TABLE role_api (
            role_id INTEGER NOT NULL REFERENCES role(id) ON DELETE CASCADE,
            api_id INTEGER NOT NULL REFERENCES api(id) ON DELETE CASCADE
        );
        INSERT INTO dept VALUES (10, 'A'), (20, 'B'), (30, 'C');
        INSERT INTO user(id, username, email, is_superuser, dept_id) VALUES
            (1, 'member-a', 'a@example.com', 0, 10),
            (2, 'member-none', 'b@example.com', 0, NULL),
            (3, 'admin', 'admin@example.com', 1, 20);
        INSERT INTO role VALUES (1, 'role');
        INSERT INTO user_role VALUES (1, 1), (3, 1);
        INSERT INTO api VALUES (1, 'GET', '/same'), (2, 'GET', '/same');
        INSERT INTO role_api VALUES (1, 1), (1, 2);
        """
    )
    return connection


def run_upgrade(connection: sqlite3.Connection) -> None:
    sql = asyncio.run(load_migration().upgrade(None))
    connection.executescript(sql)
    connection.commit()


def test_upgrade_preserves_users_roles_and_normalizes_departments(tmp_path):
    connection = foundation_database(tmp_path / "migration.sqlite3")
    run_upgrade(connection)

    assert connection.execute(
        "SELECT user_id, dept_id, is_primary FROM user_department ORDER BY user_id"
    ).fetchall() == [(1, 10, 1), (3, 20, 1)]
    assert connection.execute("SELECT id, username FROM user ORDER BY id").fetchall() == [
        (1, "member-a"),
        (2, "member-none"),
        (3, "admin"),
    ]
    assert connection.execute("SELECT * FROM user_role ORDER BY user_id").fetchall() == [(1, 1), (3, 1)]
    assert "dept_id" not in [row[1] for row in connection.execute("PRAGMA table_info(user)")]
    assert connection.execute("SELECT id FROM api ORDER BY id").fetchall() == [(1,)]
    assert connection.execute("SELECT * FROM role_api").fetchall() == [(1, 1)]


def test_upgrade_enforces_primary_and_active_document_uniqueness(tmp_path):
    connection = foundation_database(tmp_path / "constraints.sqlite3")
    run_upgrade(connection)

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO user_department(user_id, dept_id, is_primary) VALUES (1, 20, 1)")

    base = "INSERT INTO knowledge_base(id, name, is_enabled, is_deleted) VALUES (1, 'KB', 1, 0)"
    connection.execute(base)
    document = """
        INSERT INTO knowledge_document(
            knowledge_base_id, dept_id, original_filename, storage_key, media_type,
            byte_size, sha256, status, is_deleted
        ) VALUES (?, ?, ?, ?, 'text/plain', 1, ?, 'pending_upload', ?)
    """
    digest = "a" * 64
    connection.execute(document, (1, 10, "a.txt", "one", digest, 0))
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(document, (1, 10, "b.txt", "two", digest, 0))
    connection.execute(document, (1, 10, "c.txt", "three", digest, 1))
    connection.execute(document, (1, 20, "d.txt", "four", digest, 0))


def test_upgrade_rejects_orphaned_legacy_department(tmp_path):
    connection = foundation_database(tmp_path / "orphan.sqlite3")
    connection.execute("UPDATE user SET dept_id = 999 WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError, match="valid"):
        run_upgrade(connection)
    assert connection.execute("PRAGMA foreign_keys").fetchone() == (1,)

    connection.rollback()
    connection.execute("UPDATE user SET dept_id = 10 WHERE id = 1")
    run_upgrade(connection)
    assert connection.execute("SELECT user_id, dept_id FROM user_department ORDER BY user_id").fetchall() == [
        (1, 10),
        (3, 20),
    ]


def test_upgrade_enforces_foreign_keys_and_non_negative_counters(tmp_path):
    connection = foundation_database(tmp_path / "foreign-keys.sqlite3")
    run_upgrade(connection)
    connection.execute("INSERT INTO knowledge_base(id, name, is_enabled, is_deleted) VALUES (1, 'KB', 1, 0)")
    connection.execute(
        "INSERT INTO index_job(knowledge_base_id, requested_by_id, state, target_index_version) "
        "VALUES (1, 1, 'queued', 'v1')"
    )

    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE index_job SET completed_items = -1 WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("DELETE FROM dept WHERE id = 10")
    assert connection.execute("SELECT user_id FROM user_department WHERE user_id = 1").fetchall() == [(1,)]
    connection.execute("DELETE FROM index_job WHERE requested_by_id = 1")
    connection.execute("DELETE FROM user WHERE id = 1")
    assert connection.execute("SELECT user_id FROM user_department WHERE user_id = 1").fetchall() == []


def test_interrupted_upgrade_and_version_write_failure_roll_back_cleanly(tmp_path):
    migration = load_migration()
    sql = asyncio.run(migration.upgrade(None))

    interrupted = foundation_database(tmp_path / "interrupted.sqlite3")
    with pytest.raises(sqlite3.OperationalError, match="no such function"):
        interrupted.executescript(f'{sql}\nSELECT missing_migration_function();')
    interrupted.rollback()
    assert "dept_id" in [row[1] for row in interrupted.execute("PRAGMA table_info(user)")]
    run_upgrade(interrupted)

    version_failure = foundation_database(tmp_path / "version-failure.sqlite3")
    version_failure.executescript(sql)
    version_failure.rollback()
    assert "dept_id" in [row[1] for row in version_failure.execute("PRAGMA table_info(user)")]
    run_upgrade(version_failure)


def test_downgrade_rejects_lossy_conversion():
    with pytest.raises(RuntimeError, match="lossy"):
        asyncio.run(load_migration().downgrade(None))
