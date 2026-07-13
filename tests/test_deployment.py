import json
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


def test_git_ignores_root_env_but_keeps_example_trackable() -> None:
    def is_ignored(path: str) -> bool:
        result = subprocess.run(
            ["git", "check-ignore", "--no-index", "--quiet", path],
            cwd=ROOT,
            check=False,
        )
        assert result.returncode in {0, 1}, result.stderr
        return result.returncode == 0

    assert is_ignored(".env")
    assert not is_ignored(".env.example")


def test_ci_verifies_backend_frontend_and_container_builds() -> None:
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    assert workflow.startswith("name: ci\n")
    assert "permissions:\n  contents: read" in workflow
    assert "push:" in workflow and "pull_request:" in workflow
    assert "uses: actions/checkout@v4" in workflow
    assert "uses: astral-sh/setup-uv@v6" in workflow
    assert 'python-version: "3.12"' in workflow
    assert "uv sync --frozen" in workflow
    assert "uv run ruff check app tests migrations" in workflow
    assert "uv run pytest -v" in workflow
    assert "uses: pnpm/action-setup@v4" in workflow
    assert "version: 9.15.9" in workflow
    assert "uses: actions/setup-node@v4" in workflow
    assert 'node-version: "20"' in workflow
    assert "cache-dependency-path: web/pnpm-lock.yaml" in workflow
    assert "pnpm install --frozen-lockfile" in workflow
    assert "pnpm lint" in workflow
    assert "pnpm build" in workflow
    assert "needs: [backend, frontend]" in workflow
    assert "docker compose config" in workflow
    assert "docker compose build" in workflow


def test_readme_documents_foundation_operations_without_exposing_fastapi() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert "- [x] Production configuration and authentication baseline" in readme
    assert "- [ ] GroundRAG data and runtime integration" in readme
    assert "make dev-api" in readme and "make dev-web" in readme
    assert "127.0.0.1:8000" in readme and "localhost:3100" in readme
    assert "at least 32 characters" in readme
    assert "SECRET_KEY" in readme and "CORS_ORIGINS" in readme and "SITE_ADDRESS" in readme
    assert "make up" in readme and "make down" in readme
    assert "uv run python -m app.commands.create_admin" in readme
    assert "app-data" in readme and "caddy-data" in readme and "caddy-config" in readme
    assert "/api/v1/health/live" in readme and "/api/v1/health/ready" in readme
    assert "only ports `80` and `443`" in readme
    assert "FastAPI is private" in readme
    assert "Caddy serves the Vue application" in readme
    assert "Caddy is production-only" in readme


def test_english_readme_matches_foundation_security_and_operations_contract() -> None:
    readme = (ROOT / "README-en.md").read_text(encoding="utf-8")
    normalized = " ".join(readme.casefold().split())

    assert "python 3.12" in normalized
    assert "uv sync --frozen" in readme
    assert "make dev-api" in readme and "make dev-web" in readme
    assert "127.0.0.1:8000" in readme and "localhost:3100" in readme
    assert "uv run python -m app.commands.create_admin" in readme
    assert "SECRET_KEY" in readme and "at least 32 characters" in readme
    assert "make up" in readme and "Caddy" in readme and "FastAPI is private" in readme
    assert "GroundRAG data and runtime integration" in readme
    assert "not implemented" in normalized or "not yet implemented" in normalized
    assert "username: admin" not in normalized
    assert "username admin" not in normalized
    assert "password: 123456" not in normalized
    assert "password 123456" not in normalized
    assert "python 3.11" not in normalized


def test_pyproject_and_uv_lock_are_the_only_backend_dependency_sources() -> None:
    assert not (ROOT / "requirements.txt").exists()

    dependency_instruction_files = [ROOT / "README.md", ROOT / "README-en.md", ROOT / "Makefile"]
    for path in dependency_instruction_files:
        content = path.read_text(encoding="utf-8").casefold()
        assert "requirements.txt" not in content, f"stale dependency source referenced by {path.name}"

    assert (ROOT / "pyproject.toml").is_file()
    assert (ROOT / "uv.lock").is_file()


def test_prettier_accepts_repository_checkout_line_endings() -> None:
    prettier = json.loads((ROOT / "web" / ".prettierrc.json").read_text(encoding="utf-8"))

    assert prettier["endOfLine"] == "auto"
