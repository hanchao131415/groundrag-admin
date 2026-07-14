"""
RAG modules — lazy-loaded to avoid hard dependency on ML packages
(langchain, faiss, torch, etc.) during non-RAG operations like
database migrations.
"""

import importlib

__all__ = [
    "CacheService",
    "DataPreparationModule",
    "GenerationIntegrationModule",
    "IndexConstructionModule",
    "Reranker",
    "RetrievalOptimizationModule",
    "Tracer",
    "UserService",
    "create_llm",
    "create_llm_with_fallback",
    "get_langfuse_handler",
    "setup_logging",
]

__version__ = "1.0.0"

_MODULE_MAP = {
    "CacheService": ".cache_service",
    "DataPreparationModule": ".data_preparation",
    "GenerationIntegrationModule": ".generation_integration",
    "IndexConstructionModule": ".index_construction",
    "Reranker": ".reranker",
    "RetrievalOptimizationModule": ".retrieval_optimization",
    "Tracer": ".tracer",
    "UserService": ".user_service",
    "create_llm": ".llm_factory",
    "create_llm_with_fallback": ".llm_fallback",
    "get_langfuse_handler": ".observability",
    "setup_logging": ".logging_config",
}


def __getattr__(name: str):
    if name in _MODULE_MAP:
        mod = importlib.import_module(_MODULE_MAP[name], __package__)
        attr = getattr(mod, name)
        globals()[name] = attr
        return attr
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
