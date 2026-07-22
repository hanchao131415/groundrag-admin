from dataclasses import replace

from app.rag.services.index_freshness import IndexFreshnessEvaluator
from app.rag.services.index_manifest import IndexManifest


def _manifest(config_hash: str = "cfg-1") -> IndexManifest:
    return IndexManifest(
        schema_version=1,
        build_id="build-1",
        created_at="2026-07-22T08:00:00+00:00",
        corpus_hash="corpus-1",
        config_hash=config_hash,
        embedding_model="model-1",
        vector_dimension=512,
        document_count=2,
        chunk_count=4,
        departments={},
        artifacts={"index.faiss": "hash"},
    )


def test_current_manifest_needs_no_rebuild():
    result = IndexFreshnessEvaluator.evaluate(
        manifest=_manifest(), pending_document_changes=0, current_config_hash="cfg-1", build_state="idle"
    )
    assert result.index_freshness == "current"
    assert result.needs_rebuild is False
    assert result.freshness_reasons == ()


def test_document_changes_make_index_stale():
    result = IndexFreshnessEvaluator.evaluate(
        manifest=_manifest(), pending_document_changes=2, current_config_hash="cfg-1", build_state="idle"
    )
    assert result.index_freshness == "stale"
    assert result.needs_rebuild is True
    assert result.freshness_reasons == ("DOCUMENTS_CHANGED",)


def test_config_change_makes_index_stale():
    result = IndexFreshnessEvaluator.evaluate(
        manifest=replace(_manifest(), config_hash="old"),
        pending_document_changes=0,
        current_config_hash="new",
        build_state="idle",
    )
    assert result.freshness_reasons == ("CONFIG_CHANGED",)


def test_missing_manifest_requires_first_build():
    result = IndexFreshnessEvaluator.evaluate(
        manifest=None, pending_document_changes=0, current_config_hash="cfg-1", build_state="idle"
    )
    assert result.index_freshness == "missing"
    assert result.freshness_reasons == ("INDEX_MISSING",)


def test_building_and_failed_states_take_precedence():
    building = IndexFreshnessEvaluator.evaluate(
        manifest=None, pending_document_changes=3, current_config_hash="cfg-1", build_state="building"
    )
    failed = IndexFreshnessEvaluator.evaluate(
        manifest=_manifest(), pending_document_changes=0, current_config_hash="cfg-1", build_state="failed"
    )
    assert building.index_freshness == "building"
    assert building.needs_rebuild is False
    assert failed.index_freshness == "failed"
    assert failed.freshness_reasons == ("BUILD_FAILED",)


def test_failed_freshness_check_degrades_to_stale():
    result = IndexFreshnessEvaluator.evaluate(
        manifest=_manifest(),
        pending_document_changes=0,
        current_config_hash="cfg-1",
        build_state="idle",
        check_failed=True,
    )
    assert result.index_freshness == "stale"
    assert result.freshness_reasons == ("FRESHNESS_CHECK_FAILED",)
