from tortoise import fields

from .base import BaseModel, TimestampMixin
from .enums import DocumentStatus, IndexJobState, RAGQueryStatus


class UserDepartment(BaseModel):
    user = fields.ForeignKeyField("models.User", related_name="user_departments", on_delete=fields.CASCADE)
    dept = fields.ForeignKeyField("models.Dept", related_name="user_departments", on_delete=fields.RESTRICT)
    is_primary = fields.BooleanField(default=False)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "user_department"
        unique_together = (("user", "dept"),)


class KnowledgeBase(BaseModel, TimestampMixin):
    name = fields.CharField(max_length=128)
    description = fields.TextField(null=True)
    is_enabled = fields.BooleanField(default=True)
    active_index_version = fields.CharField(max_length=128, null=True)
    last_indexed_at = fields.DatetimeField(null=True)
    is_deleted = fields.BooleanField(default=False)
    deleted_at = fields.DatetimeField(null=True)
    deleted_by = fields.ForeignKeyField(
        "models.User", related_name="deleted_knowledge_bases", null=True, on_delete=fields.SET_NULL
    )

    class Meta:
        table = "knowledge_base"


class KnowledgeBaseDepartment(BaseModel):
    knowledge_base = fields.ForeignKeyField(
        "models.KnowledgeBase", related_name="department_links", on_delete=fields.CASCADE
    )
    dept = fields.ForeignKeyField("models.Dept", related_name="knowledge_base_links", on_delete=fields.RESTRICT)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "knowledge_base_department"
        unique_together = (("knowledge_base", "dept"),)


class KnowledgeDocument(BaseModel, TimestampMixin):
    knowledge_base = fields.ForeignKeyField("models.KnowledgeBase", related_name="documents", on_delete=fields.RESTRICT)
    dept = fields.ForeignKeyField("models.Dept", related_name="knowledge_documents", on_delete=fields.RESTRICT)
    original_filename = fields.CharField(max_length=255)
    storage_key = fields.CharField(max_length=512, unique=True)
    media_type = fields.CharField(max_length=128)
    byte_size = fields.BigIntField()
    sha256 = fields.CharField(max_length=64)
    status = fields.CharEnumField(DocumentStatus, default=DocumentStatus.PENDING_UPLOAD)
    error_summary = fields.CharField(max_length=512, null=True)
    is_deleted = fields.BooleanField(default=False)
    deleted_at = fields.DatetimeField(null=True)
    deleted_by = fields.ForeignKeyField(
        "models.User", related_name="deleted_knowledge_documents", null=True, on_delete=fields.SET_NULL
    )

    class Meta:
        table = "knowledge_document"


class IndexJob(BaseModel):
    knowledge_base = fields.ForeignKeyField("models.KnowledgeBase", related_name="index_jobs", on_delete=fields.RESTRICT)
    requested_by = fields.ForeignKeyField("models.User", related_name="requested_index_jobs", on_delete=fields.RESTRICT)
    state = fields.CharEnumField(IndexJobState, default=IndexJobState.QUEUED)
    target_index_version = fields.CharField(max_length=128)
    total_items = fields.IntField(default=0)
    completed_items = fields.IntField(default=0)
    failed_items = fields.IntField(default=0)
    error_summary = fields.CharField(max_length=512, null=True)
    queued_at = fields.DatetimeField(auto_now_add=True)
    started_at = fields.DatetimeField(null=True)
    completed_at = fields.DatetimeField(null=True)

    class Meta:
        table = "index_job"


class RAGQueryLog(BaseModel):
    user = fields.ForeignKeyField("models.User", related_name="rag_query_logs", on_delete=fields.RESTRICT)
    knowledge_base = fields.ForeignKeyField(
        "models.KnowledgeBase", related_name="query_logs", null=True, on_delete=fields.SET_NULL
    )
    trace_id = fields.CharField(max_length=64, unique=True)
    question_hash = fields.CharField(max_length=64)
    question_summary = fields.CharField(max_length=256)
    duration_ms = fields.IntField(default=0)
    input_tokens = fields.IntField(default=0)
    output_tokens = fields.IntField(default=0)
    estimated_cost = fields.DecimalField(max_digits=18, decimal_places=8, default=0)
    source_hit_count = fields.IntField(default=0)
    status = fields.CharEnumField(RAGQueryStatus)
    detail_json = fields.TextField(null=True, description="Full trace detail as JSON: steps, answer, error")
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "rag_query_log"


class RAGQueryLogDepartment(BaseModel):
    query_log = fields.ForeignKeyField("models.RAGQueryLog", related_name="department_links", on_delete=fields.CASCADE)
    dept = fields.ForeignKeyField("models.Dept", related_name="rag_query_log_links", on_delete=fields.RESTRICT)

    class Meta:
        table = "rag_query_log_department"
        unique_together = (("query_log", "dept"),)


class RAGEvalSample(BaseModel):
    """Labeled evaluation sample for computing retrieval quality metrics.

    Fields:
      - question: the query text
      - relevant_doc_ids: comma-separated list of ground-truth relevant document IDs
      - retrieved_doc_ids: comma-separated list of actually retrieved document IDs
      - generated_answer: LLM answer (optional)
      - precision_k / recall_k / f1_k: computed metrics for top-k
    """
    question = fields.CharField(max_length=512)
    relevant_doc_ids = fields.TextField(description="Comma-separated ground-truth doc IDs")
    retrieved_doc_ids = fields.TextField(null=True, description="Comma-separated retrieved doc IDs")
    generated_answer = fields.TextField(null=True)
    precision_at_k = fields.FloatField(null=True)
    recall_at_k = fields.FloatField(null=True)
    f1_at_k = fields.FloatField(null=True)
    k_value = fields.IntField(default=5)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "rag_eval_sample"
