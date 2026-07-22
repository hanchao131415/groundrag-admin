"""Immutable RAG snapshot and version-directory protocol.

A snapshot captures a frozen view of the index (vectorstore, BM25, department
indices, chunks, reranker) that in-flight queries can safely read while a new
build is in progress.

The on-disk layout is::

    <index_root>/
        CURRENT              # UTF-8 text: build_id of the active version
        versions/
            <build_id>/      # one directory per successful build
                manifest.json
                index.faiss
                ...
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping


@dataclass(frozen=True)
class RAGSnapshot:
    """Frozen, read-only view of a built RAG index version."""

    version: str
    manifest: Any  # IndexManifest (lazy import to avoid circular dependency)
    vectorstore: Any
    bm25_retriever: Any
    department_vectorstores: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    department_bm25: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))
    chunks: tuple[Any, ...] = ()
    reranker: Any | None = None
    retrieval: Any | None = None

    def __post_init__(self):
        if not isinstance(self.department_vectorstores, MappingProxyType):
            object.__setattr__(self, "department_vectorstores", MappingProxyType(dict(self.department_vectorstores)))
        if not isinstance(self.department_bm25, MappingProxyType):
            object.__setattr__(self, "department_bm25", MappingProxyType(dict(self.department_bm25)))


# ---------------------------------------------------------------------------
# CURRENT version protocol
# ---------------------------------------------------------------------------


def resolve_current_version(index_root: Path) -> Path:
    """Read the CURRENT pointer and return the active version directory.

    Security: rejects path-traversal (``..``) in the CURRENT value.
    """
    current_file = index_root / "CURRENT"
    if not current_file.is_file():
        raise FileNotFoundError(f"CURRENT not found at {current_file}")

    raw = current_file.read_text(encoding="utf-8").strip()
    if not raw:
        raise ValueError("CURRENT file is empty")

    if ".." in raw or "/" in raw or "\\" in raw:
        raise ValueError(f"CURRENT contains path traversal: {raw!r}")

    version_dir = index_root / "versions" / raw
    if not version_dir.is_dir():
        raise ValueError(f"Version directory does not exist: {version_dir}")

    return version_dir
