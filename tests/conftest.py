import os


os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-with-at-least-32-bytes")
os.environ.setdefault("DATABASE_PATH", ":memory:")


def _configure_in_memory_sqlite() -> None:
    from app.settings import TORTOISE_ORM

    try:
        sqlite_credentials = TORTOISE_ORM["connections"]["sqlite"]["credentials"]
    except KeyError as exc:
        raise RuntimeError("Tests require the configured 'sqlite' Tortoise connection") from exc

    sqlite_credentials["file_path"] = ":memory:"


def pytest_configure() -> None:
    _configure_in_memory_sqlite()
