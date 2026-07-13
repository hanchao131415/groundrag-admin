import sqlite3

from tortoise import connections


SQLITE_PRAGMAS = (
    "PRAGMA journal_mode=WAL",
    "PRAGMA foreign_keys=ON",
    "PRAGMA busy_timeout=5000",
)


def configure_sqlite_connection(connection: sqlite3.Connection) -> None:
    for statement in SQLITE_PRAGMAS:
        connection.execute(statement)


async def configure_tortoise_sqlite(connection_name: str = "sqlite") -> None:
    connection = connections.get(connection_name)
    for statement in SQLITE_PRAGMAS:
        await connection.execute_query(statement)
