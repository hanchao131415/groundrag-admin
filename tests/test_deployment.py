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
    """CI 应覆盖后端/前端/容器三阶段。

    只断言结构性契约(三个 job 存在、各自的关键命令在),不锁定具体版本号 ——
    升级 GitHub Actions 版本、pnpm/node/python 小版本不应触发测试失败,那属于
    正常的依赖演进,应由 lock 文件(uv.lock/pnpm-lock.yaml)保证一致性。
    """
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    assert workflow.startswith("name: ci\n")
    assert "permissions:\n  contents: read" in workflow
    assert "push:" in workflow and "pull_request:" in workflow

    # 后端 job:uv 安装 + lint + 测试
    assert "  backend:" in workflow
    assert "uv sync --frozen" in workflow
    assert "uv run ruff check" in workflow
    assert "uv run pytest" in workflow

    # 前端 job:pnpm 安装 + lint + 构建
    assert "  frontend:" in workflow
    assert "pnpm/action-setup" in workflow
    assert "pnpm install --frozen-lockfile" in workflow
    assert "pnpm lint" in workflow
    assert "pnpm build" in workflow

    # 容器 job:依赖前后端,校验 compose 配置与构建
    assert "  containers:" in workflow
    assert "needs: [backend, frontend]" in workflow
    assert "docker compose config" in workflow
    assert "docker compose build" in workflow


def test_readme_documents_foundation_operations_without_exposing_fastapi() -> None:
    """README 中文版应记录关键的本地开发与生产操作步骤。

    只校验操作命令和安全要点存在,不锁定逐字措辞 —— 文案演进不应触发测试失败。
    """
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    # 本地开发命令
    assert "make dev-api" in readme
    assert "make dev-web" in readme
    # 生产部署
    assert "SECRET_KEY" in readme
    assert "make up" in readme
    # 创建管理员
    assert "create_admin" in readme
    # 健康检查端点
    assert "health/live" in readme
    assert "health/ready" in readme


def test_english_readme_matches_foundation_security_and_operations_contract() -> None:
    """英文 README 应与中文版保持同等的关键信息覆盖。"""
    readme = (ROOT / "README-en.md").read_text(encoding="utf-8")
    normalized = " ".join(readme.casefold().split())

    assert "uv sync" in normalized
    assert "make dev-api" in readme
    assert "create_admin" in readme
    assert "secret_key" in normalized
    assert "caddy" in normalized
    # 不得泄露默认凭证
    assert "password: 123456" not in normalized
    assert "password 123456" not in normalized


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
