from pathlib import Path
from typing import Any, Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    VERSION: str = "0.1.0"
    APP_TITLE: str = "Vue FastAPI Admin"
    PROJECT_NAME: str = "Vue FastAPI Admin"
    APP_DESCRIPTION: str = "Description"

    APP_ENV: Literal["development", "test", "production"] = "development"
    DEBUG: bool = False
    SECRET_KEY: str = "change-me"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=60, ge=5, le=480)

    DATABASE_PATH: Path = Path("data/db.sqlite3")
    CORS_ORIGINS: list[str] = ["http://localhost:3100"]
    CORS_ALLOW_CREDENTIALS: bool = True
    CORS_ALLOW_METHODS: list[str] = ["*"]
    CORS_ALLOW_HEADERS: list[str] = ["*"]

    PROJECT_ROOT: str = str(Path(__file__).resolve().parent.parent)
    BASE_DIR: str = str(Path(PROJECT_ROOT).parent)
    LOGS_ROOT: str = str(Path(BASE_DIR) / "app" / "logs")
    DATETIME_FORMAT: str = "%Y-%m-%d %H:%M:%S"

    TORTOISE_ORM: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.APP_ENV == "production":
            if self.SECRET_KEY == "change-me" or len(self.SECRET_KEY) < 32:
                raise ValueError("SECRET_KEY must be changed and contain at least 32 characters in production")
            if "*" in self.CORS_ORIGINS:
                raise ValueError("CORS_ORIGINS must not contain a wildcard in production")
        return self

    def model_post_init(self, __context: Any) -> None:
        self.TORTOISE_ORM = {
            "connections": {
                "sqlite": {
                    "engine": "tortoise.backends.sqlite",
                    "credentials": {"file_path": str(self.DATABASE_PATH)},
                },
            },
            "apps": {
                "models": {
                    "models": ["app.models", "aerich.models"],
                    "default_connection": "sqlite",
                },
            },
            "use_tz": False,
            "timezone": "Asia/Shanghai",
        }


settings = Settings()
