from tortoise import fields

from app.models import (
    IndexJob,
    KnowledgeBase,
    KnowledgeBaseDepartment,
    KnowledgeDocument,
    RAGQueryLog,
    RAGQueryLogDepartment,
    User,
    UserDepartment,
)
from app.models.enums import DocumentStatus, IndexJobState, RAGQueryStatus


def test_rag_model_table_contracts():
    assert UserDepartment._meta.db_table == "user_department"
    assert KnowledgeBase._meta.db_table == "knowledge_base"
    assert KnowledgeBaseDepartment._meta.db_table == "knowledge_base_department"
    assert KnowledgeDocument._meta.db_table == "knowledge_document"
    assert IndexJob._meta.db_table == "index_job"
    assert RAGQueryLog._meta.db_table == "rag_query_log"
    assert RAGQueryLogDepartment._meta.db_table == "rag_query_log_department"
    assert "dept_id" not in User._meta.db_fields


def test_rag_enums_are_stable_strings():
    assert [status.value for status in DocumentStatus] == ["pending_upload", "ready", "failed"]
    assert [state.value for state in IndexJobState] == ["queued", "running", "succeeded", "failed"]
    assert [status.value for status in RAGQueryStatus] == ["succeeded", "failed", "rejected"]


def test_rag_models_bound_sensitive_text_and_numeric_fields():
    assert isinstance(KnowledgeDocument._meta.fields_map["error_summary"], fields.CharField)
    assert KnowledgeDocument._meta.fields_map["error_summary"].max_length == 512
    assert IndexJob._meta.fields_map["error_summary"].max_length == 512
    assert RAGQueryLog._meta.fields_map["question_summary"].max_length == 256
    assert isinstance(RAGQueryLog._meta.fields_map["estimated_cost"], fields.DecimalField)
    for name in ("total_items", "completed_items", "failed_items"):
        assert isinstance(IndexJob._meta.fields_map[name], fields.IntField)


def test_association_models_and_delete_policies():
    assert UserDepartment._meta.unique_together == (("user", "dept"),)
    assert KnowledgeBaseDepartment._meta.unique_together == (("knowledge_base", "dept"),)
    assert RAGQueryLogDepartment._meta.unique_together == (("query_log", "dept"),)
    assert UserDepartment._meta.fields_map["user"].on_delete == fields.CASCADE
    assert UserDepartment._meta.fields_map["dept"].on_delete == fields.RESTRICT
    assert KnowledgeDocument._meta.fields_map["knowledge_base"].on_delete == fields.RESTRICT
    assert KnowledgeDocument._meta.fields_map["dept"].on_delete == fields.RESTRICT
