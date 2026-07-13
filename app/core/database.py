import sqlite3

from tortoise import connections

from app.settings.config import Settings


SQLITE_PRAGMAS = (
    "PRAGMA journal_mode=WAL",
    "PRAGMA foreign_keys=ON",
    "PRAGMA busy_timeout=5000",
)


def ensure_database_parent(configured: Settings) -> None:
    if str(configured.DATABASE_PATH) != ":memory:":
        configured.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)


def configure_sqlite_connection(connection: sqlite3.Connection) -> None:
    for statement in SQLITE_PRAGMAS:
        connection.execute(statement)


async def configure_tortoise_sqlite(connection_name: str = "sqlite") -> None:
    connection = connections.get(connection_name)
    for statement in SQLITE_PRAGMAS:
        await connection.execute_query(statement)
