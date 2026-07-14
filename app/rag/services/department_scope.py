from dataclasses import dataclass

from fastapi import HTTPException
from tortoise.expressions import Q, RawSQL
from tortoise.functions import Count
from tortoise.queryset import QuerySet

from app.models import (
    KnowledgeBase,
    KnowledgeDocument,
    RAGQueryLog,
    User,
    UserDepartment,
)


@dataclass(frozen=True)
class DepartmentScope:
    unrestricted: bool
    department_ids: frozenset[int]

    def contains(self, department_id: int) -> bool:
        return self.unrestricted or department_id in self.department_ids


class DepartmentScopeService:
    @staticmethod
    async def for_user(user: User) -> DepartmentScope:
        if user.is_superuser:
            return DepartmentScope(unrestricted=True, department_ids=frozenset())

        department_ids = await UserDepartment.filter(
            user_id=user.id,
            dept__is_deleted=False,
        ).values_list("dept_id", flat=True)
        return DepartmentScope(unrestricted=False, department_ids=frozenset(department_ids))

    @staticmethod
    def require_department(scope: DepartmentScope, department_id: int) -> int:
        if not scope.contains(department_id):
            raise HTTPException(status_code=403, detail="Permission denied for department")
        return department_id

    @staticmethod
    def filter_knowledge_bases(
        queryset: QuerySet[KnowledgeBase], scope: DepartmentScope
    ) -> QuerySet[KnowledgeBase]:
        queryset = queryset.filter(is_deleted=False)
        if scope.unrestricted:
            return queryset
        return queryset.filter(department_links__dept_id__in=scope.department_ids).distinct()

    @staticmethod
    def filter_documents(
        queryset: QuerySet[KnowledgeDocument], scope: DepartmentScope
    ) -> QuerySet[KnowledgeDocument]:
        queryset = queryset.filter(
            is_deleted=False,
            dept__is_deleted=False,
            knowledge_base__is_deleted=False,
            knowledge_base__is_enabled=True,
            knowledge_base__department_links__dept_id=RawSQL('"knowledge_document"."dept_id"'),
        ).distinct()
        if scope.unrestricted:
            return queryset
        return queryset.filter(dept_id__in=scope.department_ids)

    @staticmethod
    def filter_query_logs(queryset: QuerySet[RAGQueryLog], scope: DepartmentScope) -> QuerySet[RAGQueryLog]:
        if scope.unrestricted:
            return queryset
        if not scope.department_ids:
            return queryset.annotate(snapshot_size=Count("department_links")).filter(snapshot_size=0)
        return queryset.annotate(
            outside_scope_count=Count(
                "department_links",
                _filter=Q(department_links__dept_id__not_in=scope.department_ids),
            )
        ).filter(outside_scope_count=0)
