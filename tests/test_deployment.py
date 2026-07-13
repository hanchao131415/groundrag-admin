from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_app_image_includes_versioned_migrations() -> None:
    dockerfile = (ROOT / "Dockerfile.app").read_text(encoding="utf-8")

    assert "COPY migrations ./migrations" in dockerfile
    assert "chmod -R a-w /app/migrations" in dockerfile
    assert list((ROOT / "migrations" / "models").glob("[0-9]_*.py"))


def test_compose_requires_secret_without_requiring_dotenv_file() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert "path: .env" in compose
    assert "required: false" in compose
    assert "SECRET_KEY: ${SECRET_KEY:?" in compose


def test_clean_db_does_not_delete_versioned_migrations() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    clean_db_recipe = makefile.split("clean-db:", 1)[1].split(".PHONY: migrate", 1)[0]

    assert 'name "migrations"' not in clean_db_recipe
