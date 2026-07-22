"""Versioned index manifest — data structure, serialization, and integrity validation."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


class IndexValidationError(RuntimeError):
    """Manifest integrity check failed."""


@dataclass(frozen=True)
class IndexManifest:
    """Immutable descriptor for a built index version.

    Written to ``manifest.json`` inside each version directory.
    Validation compares declared artifact hashes against on-disk files.
    """

    schema_version: int
    build_id: str
    created_at: str
    corpus_hash: str
    config_hash: str
    embedding_model: str
    vector_dimension: int
    document_count: int
    chunk_count: int
    departments: Mapping[str, int]
    artifacts: Mapping[str, str]  # relative_path -> SHA-256 hex digest

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def create(
        cls,
        *,
        build_id: str,
        artifacts: list[Path],
        corpus_hash: str,
        config_hash: str,
        embedding_model: str = "",
        vector_dimension: int = 0,
        document_count: int = 0,
        chunk_count: int = 0,
        departments: Mapping[str, int] | None = None,
    ) -> IndexManifest:
        """Build a manifest by hashing concrete artifact files on disk."""
        from datetime import UTC, datetime

        artifact_map: dict[str, str] = {}
        for path in artifacts:
            if path.is_file():
                digest = _sha256_file(path)
                artifact_map[path.name] = digest

        return cls(
            schema_version=1,
            build_id=build_id,
            created_at=datetime.now(UTC).isoformat(),
            corpus_hash=corpus_hash,
            config_hash=config_hash,
            embedding_model=embedding_model,
            vector_dimension=vector_dimension,
            document_count=document_count,
            chunk_count=chunk_count,
            departments=dict(departments or {}),
            artifacts=artifact_map,
        )

    # ------------------------------------------------------------------
    # Serialization
    # ------------------------------------------------------------------

    def write(self, directory: Path) -> None:
        """Atomically write manifest.json into *directory*."""
        payload = {
            "schema_version": self.schema_version,
            "build_id": self.build_id,
            "created_at": self.created_at,
            "corpus_hash": self.corpus_hash,
            "config_hash": self.config_hash,
            "embedding_model": self.embedding_model,
            "vector_dimension": self.vector_dimension,
            "document_count": self.document_count,
            "chunk_count": self.chunk_count,
            "departments": dict(self.departments),
            "artifacts": dict(self.artifacts),
        }
        tmp = directory / ".manifest.tmp"
        target = directory / "manifest.json"
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, target)

    @classmethod
    def load_and_validate(cls, directory: Path) -> IndexManifest:
        """Read manifest.json from *directory*, validate hash integrity, return manifest."""
        manifest_path = directory / "manifest.json"
        if not manifest_path.is_file():
            raise FileNotFoundError(f"manifest.json not found in {directory}")

        try:
            raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise IndexValidationError("MANIFEST_PARSE_ERROR") from exc

        manifest = cls(
            schema_version=raw["schema_version"],
            build_id=raw["build_id"],
            created_at=raw["created_at"],
            corpus_hash=raw["corpus_hash"],
            config_hash=raw["config_hash"],
            embedding_model=raw.get("embedding_model", ""),
            vector_dimension=raw.get("vector_dimension", 0),
            document_count=raw.get("document_count", 0),
            chunk_count=raw.get("chunk_count", 0),
            departments=raw.get("departments", {}),
            artifacts=raw.get("artifacts", {}),
        )

        if manifest.schema_version != 1:
            raise IndexValidationError("UNSUPPORTED_SCHEMA_VERSION")
        if not manifest.artifacts:
            raise IndexValidationError("ARTIFACTS_EMPTY")

        for rel_path, declared_hash in manifest.artifacts.items():
            artifact_path = directory / rel_path
            if not artifact_path.is_file():
                raise IndexValidationError(f"ARTIFACT_MISSING: {rel_path}")
            actual = _sha256_file(artifact_path)
            if actual != declared_hash:
                raise IndexValidationError(f"ARTIFACT_HASH_MISMATCH: {rel_path}")

        return manifest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _sha256_file(path: Path) -> str:
    """Return SHA-256 hex digest of a file's contents."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()
