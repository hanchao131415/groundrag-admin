import subprocess
from pathlib import Path
from uuid import uuid4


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


def test_git_tracks_multi_digit_aerich_migration_versions() -> None:
    migration = ROOT / "migrations" / "models" / f"10_ignore_contract_{uuid4().hex}.py"
    migration.write_text("# migration ignore contract\n", encoding="utf-8")
    try:
        result = subprocess.run(
            ["git", "check-ignore", "--quiet", str(migration.relative_to(ROOT))],
            cwd=ROOT,
            check=False,
        )
        assert result.returncode == 1, "numbered Aerich migrations must not be ignored"
    finally:
        migration.unlink(missing_ok=True)
