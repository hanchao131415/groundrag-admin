import sqlite3
from pathlib import Path
from unittest.mock import AsyncMock, call

import pytest


def test_configure_sqlite_connection_applies_safety_pragmas(tmp_path: Path) -> None:
    from app.core.database import configure_sqlite_connection

    connection = sqlite3.connect(tmp_path / "app.db")
    try:
        configure_sqlite_connection(connection)

        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    finally:
        connection.close()


@pytest.mark.asyncio
async def test_configure_tortoise_sqlite_executes_ordered_pragmas(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import database

    connection = AsyncMock()
    monkeypatch.setattr(database.connections, "get", lambda name: connection)

    await database.configure_tortoise_sqlite()

    assert connection.execute_query.await_args_list == [
        call("PRAGMA journal_mode=WAL"),
        call("PRAGMA foreign_keys=ON"),
        call("PRAGMA busy_timeout=5000"),
    ]


@pytest.mark.asyncio
async def test_init_db_configures_sqlite_after_aerich_initializes_connections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.core import init_app

    events: list[str] = []

    class FakeCommand:
        def __init__(self, tortoise_config: dict) -> None:
            self.tortoise_config = tortoise_config

        async def init_db(self, safe: bool) -> None:
            events.append("init_db")

        async def init(self) -> None:
            events.append("init")

        async def migrate(self) -> None:
            events.append("migrate")

        async def upgrade(self, run_in_transaction: bool) -> None:
            events.append("upgrade")

    async def fake_configure_tortoise_sqlite() -> None:
        events.append("configure")

    monkeypatch.setattr(init_app, "Command", FakeCommand)
    monkeypatch.setattr(init_app, "configure_tortoise_sqlite", fake_configure_tortoise_sqlite, raising=False)

    await init_app.init_db()

    assert events == ["init_db", "init", "configure", "migrate", "upgrade"]
