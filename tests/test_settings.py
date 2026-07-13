from pathlib import Path

import pytest
from pydantic import ValidationError

from app.settings.config import Settings


def test_production_rejects_default_secret_key(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(APP_ENV="production", SECRET_KEY="change-me", DATABASE_PATH=tmp_path / "app.db")


def test_production_rejects_weak_secret_key(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="short",
            DATABASE_PATH=tmp_path / "app.db",
            CORS_ORIGINS=["https://admin.example.com"],
        )


def test_production_rejects_wildcard_cors_origins(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="a" * 32,
            DATABASE_PATH=tmp_path / "app.db",
            CORS_ORIGINS=["*"],
        )


@pytest.mark.parametrize("app_env", ["development", "test"])
def test_non_production_settings_have_typed_environment_values(tmp_path: Path, app_env: str) -> None:
    database_path = tmp_path / "app.db"

    configured = Settings(
        APP_ENV=app_env,
        DEBUG=True,
        SECRET_KEY="local-secret",
        JWT_ACCESS_TOKEN_EXPIRE_MINUTES=120,
        DATABASE_PATH=database_path,
        CORS_ORIGINS=["http://localhost:3100"],
    )

    assert configured.APP_ENV == app_env
    assert configured.DEBUG is True
    assert configured.DATABASE_PATH == database_path
    assert configured.JWT_ACCESS_TOKEN_EXPIRE_MINUTES == 120
    assert configured.CORS_ORIGINS == ["http://localhost:3100"]
    assert configured.TORTOISE_ORM["connections"]["sqlite"]["credentials"]["file_path"] == str(database_path)


def test_relative_database_path_is_resolved_against_project_base(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    configured = Settings(BASE_DIR=str(tmp_path), DATABASE_PATH="data/custom.db")

    expected_path = Path(__file__).resolve().parents[1] / "data" / "custom.db"
    assert configured.DATABASE_PATH == expected_path
    assert configured.TORTOISE_ORM["connections"]["sqlite"]["credentials"]["file_path"] == str(expected_path)


def test_separate_settings_instance_builds_orm_from_its_database_path(tmp_path: Path) -> None:
    database_path = tmp_path / "separate.db"

    configured = Settings(DATABASE_PATH=database_path)

    assert "TORTOISE_ORM" not in configured.model_fields_set
    assert configured.TORTOISE_ORM["connections"]["sqlite"]["credentials"]["file_path"] == str(database_path)
