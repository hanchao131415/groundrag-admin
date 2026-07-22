from datetime import UTC, datetime
import asyncio
import hashlib
import os
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from tortoise.backends.base.client import BaseDBAsyncClient
from tortoise.exceptions import DBConnectionError, IntegrityError, OperationalError, TransactionManagementError
from tortoise.transactions import in_transaction

from app.models import Dept, KnowledgeDocument, User
from app.models.enums import DocumentStatus
from app.rag.schemas.documents import DocumentCreate, DocumentPage, DocumentRead, DocumentUpdate

from .department_scope import DepartmentScope, DepartmentScopeService


DATABASE_EXCEPTIONS = (DBConnectionError, IntegrityError, OperationalError, TransactionManagementError)
IDENTITY_FIELDS = {"dept_id", "filename", "media_type", "byte_size", "sha256"}
ACTIVE_DOCUMENT_UNIQUE_COLUMNS = {
    "knowledge_document.dept_id",
    "knowledge_document.sha256",
}


def _error(status_code: int, detail: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail=detail)


def _is_active_document_unique_violation(exc: IntegrityError) -> bool:
    prefix = "UNIQUE constraint failed: "
    message = str(exc)
    if not message.startswith(prefix):
        return False
    columns = {column.strip() for column in message.removeprefix(prefix).split(",")}
    return columns == ACTIVE_DOCUMENT_UNIQUE_COLUMNS


def _resolve_storage_path(data_dir: Path, storage_key: str) -> Path | None:
    """Resolve a database storage key without allowing it to escape the document root."""
    root = data_dir.resolve()
    candidate = (root / Path(storage_key)).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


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
    async def _validate_dept(scope: DepartmentScope, dept_id: int, connection: BaseDBAsyncClient) -> None:
        """校验目标部门在用户权限范围内(移除知识库后,文档直接挂部门)。"""
        if not scope.contains(dept_id):
            raise _error(404, "RESOURCE_NOT_FOUND")

    @classmethod
    async def list(cls, user: User, *, page: int, page_size: int, filename: str | None = None) -> DocumentPage:
        scope = await cls._scope(user)
        queryset = DepartmentScopeService.filter_documents(KnowledgeDocument.all(), scope)
        normalized_filename = (filename or "").strip()
        if normalized_filename:
            queryset = queryset.filter(original_filename__icontains=normalized_filename)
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
                await cls._validate_dept(scope, data.dept_id, connection)
                document = await KnowledgeDocument.create(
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
            if _is_active_document_unique_violation(exc):
                raise _error(409, "DOCUMENT_DUPLICATE") from exc
            raise _error(500, "DATABASE_ERROR") from exc
        except DATABASE_EXCEPTIONS as exc:
            raise _error(500, "DATABASE_ERROR") from exc
        return result

    @classmethod
    async def upload(
        cls,
        user: User,
        *,
        dept_id: int,
        filename: str,
        media_type: str,
        content: bytes,
        data_dir: Path,
    ) -> DocumentRead:
        """Persist an uploaded file and its metadata as one traceable document."""
        sha256 = hashlib.sha256(content).hexdigest()
        data = DocumentCreate(
            dept_id=dept_id,
            filename=filename,
            media_type=media_type,
            byte_size=len(content),
            sha256=sha256,
        )
        scope = await cls._scope(user)
        if not scope.contains(dept_id):
            raise _error(404, "RESOURCE_NOT_FOUND")

        dept = await Dept.filter(id=dept_id, is_deleted=False).first()
        if dept is None:
            raise _error(404, "RESOURCE_NOT_FOUND")
        relative_key = Path(dept.name) / f"{uuid4().hex}{Path(data.filename).suffix.lower()}"
        target = data_dir / relative_key
        temp = target.with_name(f".{target.name}.uploading")
        document = None
        try:
            document = await KnowledgeDocument.create(
                dept_id=data.dept_id,
                original_filename=data.filename,
                storage_key=relative_key.as_posix(),
                media_type=data.media_type,
                byte_size=data.byte_size,
                sha256=data.sha256,
                status=DocumentStatus.PENDING_UPLOAD,
            )
            await asyncio.to_thread(target.parent.mkdir, parents=True, exist_ok=True)
            await asyncio.to_thread(temp.write_bytes, content)
            await asyncio.to_thread(os.replace, temp, target)
            document.status = DocumentStatus.READY
            await document.save(update_fields=["status", "updated_at"])
            return cls._serialize(document)
        except IntegrityError as exc:
            if _is_active_document_unique_violation(exc):
                raise _error(409, "DOCUMENT_DUPLICATE") from exc
            raise _error(500, "DATABASE_ERROR") from exc
        except Exception as exc:
            if temp.exists():
                await asyncio.to_thread(temp.unlink)
            if target.exists():
                await asyncio.to_thread(target.unlink)
            if document is not None:
                document.status = DocumentStatus.FAILED
                document.error_summary = str(exc)[:512]
                await document.save(update_fields=["status", "error_summary", "updated_at"])
            raise _error(500, "UPLOAD_FAILED") from exc

    @classmethod
    async def update(cls, user: User, document_id: int, data: DocumentUpdate) -> DocumentRead:
        scope = await cls._scope(user)
        changes = data.model_dump(exclude_unset=True, exclude_none=True)
        try:
            async with in_transaction() as connection:
                document = (
                    await DepartmentScopeService.filter_documents(KnowledgeDocument.filter(id=document_id), scope)
                    .using_db(connection)
                    .first()
                )
                if document is None:
                    raise _error(404, "RESOURCE_NOT_FOUND")
                if changes and document.status != DocumentStatus.PENDING_UPLOAD:
                    raise _error(409, "DOCUMENT_IDENTITY_LOCKED")
                if changes:
                    target_dept = int(changes.get("dept_id", document.dept_id))
                    await cls._validate_dept(scope, target_dept, connection)
                    field_map = {
                        "filename": "original_filename",
                        **{name: name for name in IDENTITY_FIELDS - {"filename"}},
                    }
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
            if _is_active_document_unique_violation(exc):
                raise _error(409, "DOCUMENT_DUPLICATE") from exc
            raise _error(500, "DATABASE_ERROR") from exc
        except DATABASE_EXCEPTIONS as exc:
            raise _error(500, "DATABASE_ERROR") from exc
        return result

    @classmethod
    async def delete(cls, user: User, document_id: int, *, data_dir: Path | None = None) -> None:
        scope = await cls._scope(user)
        staged_path = None
        original_path = None
        try:
            existing = await KnowledgeDocument.filter(id=document_id).first()
            if existing is None or not scope.contains(existing.dept_id):
                raise _error(404, "RESOURCE_NOT_FOUND")
            if existing.is_deleted:
                return
            if data_dir is not None:
                original_path = _resolve_storage_path(data_dir, existing.storage_key)
                if original_path is not None and original_path.is_file():
                    staged_path = data_dir / ".trash" / f"{uuid4().hex}.deleted"
                    await asyncio.to_thread(staged_path.parent.mkdir, parents=True, exist_ok=True)
                    await asyncio.to_thread(os.replace, original_path, staged_path)

            async with in_transaction() as connection:
                document = await KnowledgeDocument.filter(id=document_id).using_db(connection).first()
                if document is None or not scope.contains(document.dept_id):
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
            if staged_path is not None and original_path is not None and staged_path.exists():
                await asyncio.to_thread(original_path.parent.mkdir, parents=True, exist_ok=True)
                await asyncio.to_thread(os.replace, staged_path, original_path)
            raise
        except DATABASE_EXCEPTIONS as exc:
            if staged_path is not None and original_path is not None and staged_path.exists():
                await asyncio.to_thread(original_path.parent.mkdir, parents=True, exist_ok=True)
                await asyncio.to_thread(os.replace, staged_path, original_path)
            raise _error(500, "DATABASE_ERROR") from exc
        if staged_path is not None and staged_path.exists():
            await asyncio.to_thread(staged_path.unlink)
