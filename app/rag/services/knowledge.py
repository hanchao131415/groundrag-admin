from collections.abc import Sequence
from datetime import UTC, datetime

from fastapi import HTTPException
from tortoise.backends.base.client import BaseDBAsyncClient
from tortoise.exceptions import (
    DBConnectionError,
    IntegrityError,
    OperationalError,
    TransactionManagementError,
)
from tortoise.transactions import in_transaction

from app.models import Dept, KnowledgeBase, KnowledgeBaseDepartment, User
from app.rag.schemas.knowledge import (
    KnowledgeBaseCreate,
    KnowledgeBasePage,
    KnowledgeBaseRead,
    KnowledgeBaseUpdate,
)

from .department_scope import DepartmentScope, DepartmentScopeService


RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
DATABASE_ERROR = "DATABASE_ERROR"
DATABASE_EXCEPTIONS = (
    DBConnectionError,
    IntegrityError,
    OperationalError,
    TransactionManagementError,
)


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail=RESOURCE_NOT_FOUND)


def _database_error() -> HTTPException:
    return HTTPException(status_code=500, detail=DATABASE_ERROR)


class KnowledgeBaseService:
    @staticmethod
    async def _scope(user: User) -> DepartmentScope:
        try:
            return await DepartmentScopeService.for_user(user)
        except DATABASE_EXCEPTIONS as exc:
            raise _database_error() from exc

    @staticmethod
    async def _serialize(
        knowledge_base: KnowledgeBase,
        scope: DepartmentScope,
        connection: BaseDBAsyncClient | None = None,
        department_ids: Sequence[int] | None = None,
    ) -> KnowledgeBaseRead:
        if department_ids is None:
            links = KnowledgeBaseDepartment.filter(knowledge_base_id=knowledge_base.id)
            if connection is not None:
                links = links.using_db(connection)
            department_ids = await links.values_list("dept_id", flat=True)
        visible_department_ids = sorted(
            department_ids
            if scope.unrestricted
            else set(department_ids).intersection(scope.department_ids)
        )
        return KnowledgeBaseRead(
            id=knowledge_base.id,
            name=knowledge_base.name,
            description=knowledge_base.description,
            is_enabled=knowledge_base.is_enabled,
            department_ids=visible_department_ids,
            created_at=knowledge_base.created_at,
            updated_at=knowledge_base.updated_at,
        )

    @staticmethod
    async def _active_departments(
        department_ids: Sequence[int], connection: BaseDBAsyncClient
    ) -> set[int]:
        found = await Dept.filter(id__in=department_ids, is_deleted=False).using_db(connection).values_list(
            "id", flat=True
        )
        if set(found) != set(department_ids):
            raise _not_found()
        return set(found)

    @staticmethod
    def _require_all(scope: DepartmentScope, department_ids: Sequence[int]) -> None:
        if not scope.unrestricted and (
            not department_ids or not set(department_ids).issubset(scope.department_ids)
        ):
            raise _not_found()

    @classmethod
    async def list(cls, user: User, *, page: int, page_size: int) -> KnowledgeBasePage:
        scope = await cls._scope(user)
        queryset = DepartmentScopeService.filter_knowledge_bases(KnowledgeBase.all(), scope)
        try:
            total = await queryset.count()
            rows = await queryset.order_by("-id").offset((page - 1) * page_size).limit(page_size)
            row_ids = [row.id for row in rows]
            links = await KnowledgeBaseDepartment.filter(
                knowledge_base_id__in=row_ids
            ).values_list("knowledge_base_id", "dept_id")
            department_ids_by_knowledge_base: dict[int, list[int]] = {row_id: [] for row_id in row_ids}
            for knowledge_base_id, department_id in links:
                department_ids_by_knowledge_base[knowledge_base_id].append(department_id)
            items = [
                await cls._serialize(
                    row,
                    scope,
                    department_ids=department_ids_by_knowledge_base[row.id],
                )
                for row in rows
            ]
        except DATABASE_EXCEPTIONS as exc:
            raise _database_error() from exc
        return KnowledgeBasePage(items=items, total=total, page=page, page_size=page_size)

    @classmethod
    async def detail(cls, user: User, knowledge_base_id: int) -> KnowledgeBaseRead:
        scope = await cls._scope(user)
        try:
            knowledge_base = await DepartmentScopeService.filter_knowledge_bases(
                KnowledgeBase.filter(id=knowledge_base_id), scope
            ).first()
            if knowledge_base is None:
                raise _not_found()
            return await cls._serialize(knowledge_base, scope)
        except DATABASE_EXCEPTIONS as exc:
            raise _database_error() from exc

    @classmethod
    async def create(cls, user: User, data: KnowledgeBaseCreate) -> KnowledgeBaseRead:
        scope = await cls._scope(user)
        cls._require_all(scope, data.department_ids)
        try:
            async with in_transaction() as connection:
                await cls._active_departments(data.department_ids, connection)
                knowledge_base = await KnowledgeBase.create(
                    name=data.name,
                    description=data.description,
                    using_db=connection,
                )
                await KnowledgeBaseDepartment.bulk_create(
                    [
                        KnowledgeBaseDepartment(knowledge_base_id=knowledge_base.id, dept_id=department_id)
                        for department_id in data.department_ids
                    ],
                    using_db=connection,
                )
                result = await cls._serialize(knowledge_base, scope, connection)
        except HTTPException:
            raise
        except DATABASE_EXCEPTIONS as exc:
            raise _database_error() from exc
        return result

    @classmethod
    async def update(
        cls, user: User, knowledge_base_id: int, data: KnowledgeBaseUpdate
    ) -> KnowledgeBaseRead:
        scope = await cls._scope(user)
        try:
            async with in_transaction() as connection:
                knowledge_base = await KnowledgeBase.filter(
                    id=knowledge_base_id, is_deleted=False
                ).using_db(connection).first()
                if knowledge_base is None:
                    raise _not_found()
                existing_ids = await KnowledgeBaseDepartment.filter(
                    knowledge_base_id=knowledge_base_id
                ).using_db(connection).values_list("dept_id", flat=True)
                cls._require_all(scope, existing_ids)
                cls._require_all(scope, data.department_ids)
                await cls._active_departments(data.department_ids, connection)

                knowledge_base.name = data.name
                knowledge_base.description = data.description
                await knowledge_base.save(using_db=connection, update_fields=["name", "description", "updated_at"])
                await KnowledgeBaseDepartment.filter(knowledge_base_id=knowledge_base_id).using_db(connection).delete()
                await KnowledgeBaseDepartment.bulk_create(
                    [
                        KnowledgeBaseDepartment(knowledge_base_id=knowledge_base_id, dept_id=department_id)
                        for department_id in data.department_ids
                    ],
                    using_db=connection,
                )
                result = await cls._serialize(knowledge_base, scope, connection)
        except HTTPException:
            raise
        except DATABASE_EXCEPTIONS as exc:
            raise _database_error() from exc
        return result

    @classmethod
    async def delete(cls, user: User, knowledge_base_id: int) -> None:
        scope = await cls._scope(user)
        try:
            async with in_transaction() as connection:
                knowledge_base = await KnowledgeBase.filter(id=knowledge_base_id).using_db(connection).first()
                if knowledge_base is None:
                    raise _not_found()
                existing_ids = await KnowledgeBaseDepartment.filter(
                    knowledge_base_id=knowledge_base_id
                ).using_db(connection).values_list("dept_id", flat=True)
                cls._require_all(scope, existing_ids)
                if knowledge_base.is_deleted:
                    return
                knowledge_base.is_deleted = True
                knowledge_base.deleted_at = datetime.now(UTC)
                knowledge_base.deleted_by_id = user.id
                await knowledge_base.save(
                    using_db=connection,
                    update_fields=["is_deleted", "deleted_at", "deleted_by_id", "updated_at"],
                )
        except HTTPException:
            raise
        except DATABASE_EXCEPTIONS as exc:
            raise _database_error() from exc
