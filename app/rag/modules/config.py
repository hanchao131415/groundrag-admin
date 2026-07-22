"""
RAG module configuration bridge.

Provides DEFAULT_CONFIG in the format the migrated GroundRAG modules expect,
backed by environment variables (compatible with the app's .env file).
"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _env(key: str, default: str = "") -> str:
    return os.getenv(key, default)


@dataclass
class RAGConfig:
    """RAG subsystem configuration — mirrors the GroundRAG RAGConfig interface."""

    # Data
    data_path: str = _env("RAG_DATA_PATH", str(Path(__file__).resolve().parent.parent.parent.parent / "data" / "docs"))
    index_save_path: str = _env("RAG_INDEX_PATH", str(Path(__file__).resolve().parent.parent.parent.parent / "data" / "vector_index"))

    # Chunking
    chunk_size: int = int(_env("RAG_CHUNK_SIZE", "500"))
    chunk_overlap: int = int(_env("RAG_CHUNK_OVERLAP", "25"))

    # Retrieval
    embedding_model: str = _env("RAG_EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5")
    top_k: int = int(_env("RAG_TOP_K", "3"))
    vector_search_k: int = int(_env("RAG_VECTOR_K", "5"))
    bm25_search_k: int = int(_env("RAG_BM25_K", "5"))
    rrf_k: int = int(_env("RAG_RRF_K", "60"))
    vector_score_threshold: float = float(_env("RAG_VECTOR_SCORE_THRESHOLD", "0.3"))
    rerank_threshold: float = float(_env("RAG_RERANK_THRESHOLD", "0.3"))

    # Execution — bounded concurrency for sync ML work
    query_workers: int = int(_env("RAG_QUERY_WORKERS", "2"))
    query_concurrency: int = int(_env("RAG_QUERY_CONCURRENCY", "2"))
    query_acquire_timeout: float = float(_env("RAG_QUERY_ACQUIRE_TIMEOUT", "2.0"))
    sse_queue_size: int = int(_env("RAG_SSE_QUEUE_SIZE", "32"))

    # Cache
    cache_max_entries: int = int(_env("RAG_CACHE_MAX_ENTRIES", "512"))
    cache_ttl_seconds: int = int(_env("RAG_CACHE_TTL_SECONDS", "1800"))
    cache_dir: str = _env("RAG_CACHE_DIR", str(Path(__file__).resolve().parent.parent.parent.parent / "data" / "cache"))
    model_cache_dir: str = _env("RAG_MODEL_CACHE_DIR", str(Path(__file__).resolve().parent.parent.parent.parent / "data" / "model_cache"))
    disk_cache_size_mb: int = int(_env("RAG_DISK_CACHE_SIZE_MB", "512"))

    # LLM
    llm_provider: str = _env("LLM_PROVIDER", "zhipu")
    llm_base_url: str = _env("LLM_BASE_URL", "https://open.bigmodel.cn/api/paas/v4/")
    llm_api_key: str = _env("LLM_API_KEY", "")
    llm_model: str = _env("LLM_MODEL", "glm-4-flash")
    temperature: float = float(_env("LLM_TEMPERATURE", "0.1"))
    max_tokens: int = int(_env("LLM_MAX_TOKENS", "2048"))
    llm_fallback_providers: str = _env("LLM_FALLBACK_PROVIDERS", "")
    llm_fallback_api_keys: str = _env("LLM_FALLBACK_API_KEYS", "")
    llm_fallback_models: str = _env("LLM_FALLBACK_MODELS", "")
    llm_fallback_base_urls: str = _env("LLM_FALLBACK_BASE_URLS", "")

    # JWT
    jwt_secret: str = _env("JWT_SECRET", "rag-dev-secret-change-me-in-production")
    jwt_expire_hours: int = int(_env("JWT_EXPIRE_HOURS", "24"))

    def validate(self) -> list:
        missing = []
        if not self.llm_api_key:
            missing.append("LLM_API_KEY")
        if not Path(self.data_path).exists():
            missing.append(f"data_path does not exist: {self.data_path}")
        if self.query_workers < 1:
            missing.append("RAG_QUERY_WORKERS must be >= 1")
        if self.query_concurrency < 1:
            missing.append("RAG_QUERY_CONCURRENCY must be >= 1")
        if self.query_acquire_timeout <= 0:
            missing.append("RAG_QUERY_ACQUIRE_TIMEOUT must be > 0")
        return missing


DEFAULT_CONFIG = RAGConfig()
