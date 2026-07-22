import logging
from pathlib import Path

import app as app_module
from fastapi import FastAPI

from app import app
from app.settings import TORTOISE_ORM


def test_app_is_fastapi_with_openapi_enabled():
    assert isinstance(app, FastAPI)
    assert app.openapi_url == "/openapi.json"


def test_tests_use_in_memory_sqlite():
    # 只验证测试环境用内存 SQLite,不实际启动 lifespan(aerich 在 :memory: 上行为
    # 不稳定;实际启动验证由 test_app_smoke 端到端覆盖)
    sqlite_credentials = TORTOISE_ORM["connections"]["sqlite"]["credentials"]
    assert sqlite_credentials["file_path"] == ":memory:"


def test_rag_logging_bootstrap_is_info_and_idempotent():
    assert hasattr(app_module, "configure_rag_logging")
    root = logging.getLogger()
    rag_logger = logging.getLogger("app.rag")
    previous_level = rag_logger.level
    previous_propagate = rag_logger.propagate
    before = tuple(root.handlers)
    try:
        rag_logger.setLevel(logging.WARNING)
        rag_logger.propagate = False

        app_module.configure_rag_logging()
        app_module.configure_rag_logging()

        assert rag_logger.getEffectiveLevel() <= logging.INFO
        assert rag_logger.propagate is True
        assert tuple(root.handlers) == before
    finally:
        rag_logger.setLevel(previous_level)
        rag_logger.propagate = previous_propagate


def test_rag_runtime_log_messages_are_windows_console_safe():
    """RAG 运行时日志不应包含 Windows GBK 控制台无法输出的图形符号。"""
    rag_root = Path(__file__).parents[1] / "app" / "rag"
    runtime_log_lines = "\n".join(
        line
        for path in rag_root.rglob("*.py")
        for line in path.read_text(encoding="utf-8").splitlines()
        if "logger." in line or "_log(" in line
    )
    for marker in ("✓", "✗", "📂", "💾", "🤖", "✅", "❌", "⚠️"):
        assert marker not in runtime_log_lines
