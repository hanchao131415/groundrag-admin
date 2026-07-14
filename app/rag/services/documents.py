from datetime import UTC, datetime
from uuid import uuid4

from fastapi import HTTPException
from tortoise.backends.base.client import BaseDBAsyncClient
from tortoise.exceptions import DBConnectionError, IntegrityError, OperationalError, TransactionManagementError
from tortoise.transactions import in_transaction

from app.models import KnowledgeBase, KnowledgeBaseDepartment, KnowledgeDocument, User
from app.models.enums import DocumentStatus
from app.rag.schemas.documents import DocumentCreate, DocumentPage, DocumentRead, DocumentUpdate

from .department_scope import DepartmentScope, DepartmentScopeService


DATABASE_EXCEPTIONS = (DBConnectionError, IntegrityError, OperationalError, TransactionManagementError)
IDENTITY_FIELDS = {"knowledge_base_id", "dept_id", "filename", "media_type", "byte_size", "sha256"}


def _error(status_code: int, detail: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail=detail)


class DocumentService:
    @staticmethod
    async def _scope(user: User) -> DepartmentScope:
        try:
            return await DepartmentScopeService.for_user(user)
        except DATABASE_EXCEPTIONS as exc:
            raise _error(500, "DATABASE_ERROR") from exc

    @staticmethod
    def _serialize(document: KnowledgeDocument) -> DocumentRead:
        return DocumentRead(
            id=document.id,
            knowledge_base_id=document.knowledge_base_id,
            dept_id=document.dept_id,
            filename=document.original_filename,
            storage_key=document.storage_key,
            media_type=document.media_type,
            byte_size=document.byte_size,
            sha256=document.sha256,
            status=document.status,
            error_summary=document.error_summary,
            created_at=document.created_at,
            updated_at=document.updated_at,
        )

    @staticmethod
    async def _validate_target(
        scope: DepartmentScope, knowledge_base_id: int, dept_id: int, connection: BaseDBAsyncClient
    ) -> None:
        if not scope.contains(dept_id):
            raise _error(404, "RESOURCE_NOT_FOUND")
        valid = await KnowledgeBase.filter(
            id=knowledge_base_id, is_deleted=False, is_enabled=True
        ).using_db(connection).exists()
        linked = await KnowledgeBaseDepartment.filter(
            knowledge_base_id=knowledge_base_id, dept_id=dept_id, dept__is_deleted=False
        ).using_db(connection).exists()
        if not valid or not linked:
            raise _error(404, "RESOURCE_NOT_FOUND")

    @staticmethod
    async def _is_duplicate(data: DocumentCreate | dict[str, object]) -> bool:
        if isinstance(data, DocumentCreate):
            knowledge_base_id, dept_id, sha256 = data.knowledge_base_id, data.dept_id, data.sha256
        else:
            knowledge_base_id = int(data["knowledge_base_id"])
            dept_id = int(data["dept_id"])
            sha256 = str(data["sha256"])
        return await KnowledgeDocument.filter(
            knowledge_base_id=knowledge_base_id, dept_id=dept_id, sha256=sha256, is_deleted=False
        ).exists()

    @classmethod
    async def list(cls, user: User, *, page: int, page_size: int) -> DocumentPage:
        scope = await cls._scope(user)
        queryset = DepartmentScopeService.filter_documents(KnowledgeDocument.all(), scope)
        try:
            total = await queryset.count()
            rows = await queryset.order_by("-id").offset((page - 1) * page_size).limit(page_size)
            items = [cls._serialize(row) for row in rows]
        except DATABASE_EXCEPTIONS as exc:
            raise _error(500, "DATABASE_ERROR") from exc
        return DocumentPage(items=items, total=total, page=page, page_size=page_size)

    @classmethod
    async def detail(cls, user: User, document_id: int) -> DocumentRead:
        scope = await cls._scope(user)
        try:
            document = await DepartmentScopeService.filter_documents(
                KnowledgeDocument.filter(id=document_id), scope
            ).first()
            if document is None:
                raise _error(404, "RESOURCE_NOT_FOUND")
            return cls._serialize(document)
        except HTTPException:
            raise
        except DATABASE_EXCEPTIONS as exc:
            raise _error(500, "DATABASE_ERROR") from exc

    @classmethod
    async def create(cls, user: User, data: DocumentCreate) -> DocumentRead:
        scope = await cls._scope(user)
        try:
            async with in_transaction() as connection:
                await cls._validate_target(scope, data.knowledge_base_id, data.dept_id, connection)
                document = await KnowledgeDocument.create(
                    knowledge_base_id=data.knowledge_base_id,
                    dept_id=data.dept_id,
                    original_filename=data.filename,
                    storage_key=uuid4().hex,
                    media_type=data.media_type,
                    byte_size=data.byte_size,
                    sha256=data.sha256,
                    status=DocumentStatus.PENDING_UPLOAD,
                    using_db=connection,
                )
                result = cls._serialize(document)
        except HTTPException:
            raise
        except IntegrityError as exc:
            if await cls._is_duplicate(data):
                raise _error(409, "DOCUMENT_DUPLICATE") from exc
            raise _error(500, "DATABASE_ERROR") from exc
        except DATABASE_EXCEPTIONS as exc:
            raise _error(500, "DATABASE_ERROR") from exc
        return result

    @classmethod
    async def update(cls, user: User, document_id: int, data: DocumentUpdate) -> DocumentRead:
        scope = await cls._scope(user)
        changes = data.model_dump(exclude_unset=True, exclude_none=True)
        target: dict[str, object] | None = None
        try:
            async with in_transaction() as connection:
                document = await DepartmentScopeService.filter_documents(
                    KnowledgeDocument.filter(id=document_id), scope
                ).using_db(connection).first()
                if document is None:
                    raise _error(404, "RESOURCE_NOT_FOUND")
                if changes and document.status != DocumentStatus.PENDING_UPLOAD:
                    raise _error(409, "DOCUMENT_IDENTITY_LOCKED")
                target = {
                    "knowledge_base_id": changes.get("knowledge_base_id", document.knowledge_base_id),
                    "dept_id": changes.get("dept_id", document.dept_id),
                    "sha256": changes.get("sha256", document.sha256),
                }
                if changes:
                    await cls._validate_target(
                        scope, int(target["knowledge_base_id"]), int(target["dept_id"]), connection
                    )
                    field_map = {"filename": "original_filename", **{name: name for name in IDENTITY_FIELDS - {"filename"}}}
                    update_fields = []
                    for name, value in changes.items():
                        model_field = field_map[name]
                        setattr(document, model_field, value)
                        update_fields.append(model_field)
                    await document.save(using_db=connection, update_fields=[*update_fields, "updated_at"])
                result = cls._serialize(document)
        except HTTPException:
            raise
        except IntegrityError as exc:
            if target is not None and await cls._is_duplicate(target):
                raise _error(409, "DOCUMENT_DUPLICATE") from exc
            raise _error(500, "DATABASE_ERROR") from exc
        except DATABASE_EXCEPTIONS as exc:
            raise _error(500, "DATABASE_ERROR") from exc
        return result

    @classmethod
    async def delete(cls, user: User, document_id: int) -> None:
        scope = await cls._scope(user)
        try:
            async with in_transaction() as connection:
                document = await KnowledgeDocument.filter(id=document_id).using_db(connection).first()
                if document is None or not scope.contains(document.dept_id):
                    raise _error(404, "RESOURCE_NOT_FOUND")
                knowledge_base = await KnowledgeBase.filter(id=document.knowledge_base_id).using_db(connection).first()
                if knowledge_base is None or knowledge_base.is_deleted:
                    raise _error(404, "RESOURCE_NOT_FOUND")
                if document.is_deleted:
                    return
                document.is_deleted = True
                document.deleted_at = datetime.now(UTC)
                document.deleted_by_id = user.id
                await document.save(
                    using_db=connection,
                    update_fields=["is_deleted", "deleted_at", "deleted_by_id", "updated_at"],
                )
        except HTTPException:
            raise
        except DATABASE_EXCEPTIONS as exc:
            raise _error(500, "DATABASE_ERROR") from exc
