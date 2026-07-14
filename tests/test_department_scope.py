from decimal import Decimal

import pytest
from fastapi import HTTPException
from tortoise import Tortoise

from app.models import (
    Dept,
    DeptClosure,
    KnowledgeBase,
    KnowledgeBaseDepartment,
    KnowledgeDocument,
    RAGQueryLog,
    RAGQueryLogDepartment,
    User,
    UserDepartment,
)
from app.models.enums import DocumentStatus, RAGQueryStatus
from app.rag.services.department_scope import DepartmentScope, DepartmentScopeService


@pytest.fixture
async def tortoise_db():
    await Tortoise.init(
        config={
            "connections": {"sqlite": "sqlite://:memory:"},
            "apps": {
                "models": {
                    "models": ["app.models.admin", "app.models.rag"],
                    "default_connection": "sqlite",
                }
            },
        }
    )
    await Tortoise.generate_schemas()
    try:
        yield
    finally:
        await Tortoise.close_connections()
        await Tortoise._reset_apps()


async def create_user(username: str, *, is_superuser: bool = False) -> User:
    return await User.create(
        username=username,
        email=f"{username}@example.com",
        password="hash",
        is_superuser=is_superuser,
    )


async def create_document(
    knowledge_base: KnowledgeBase,
    dept: Dept,
    filename: str,
    *,
    is_deleted: bool = False,
) -> KnowledgeDocument:
    return await KnowledgeDocument.create(
        knowledge_base=knowledge_base,
        dept=dept,
        original_filename=filename,
        storage_key=f"documents/{filename}",
        media_type="text/plain",
        byte_size=10,
        sha256=filename.ljust(64, "0")[:64],
        status=DocumentStatus.READY,
        is_deleted=is_deleted,
    )


async def create_query_log(user: User, trace_id: str) -> RAGQueryLog:
    return await RAGQueryLog.create(
        user=user,
        trace_id=trace_id,
        question_hash=trace_id.ljust(64, "0")[:64],
        question_summary=trace_id,
        estimated_cost=Decimal("0"),
        status=RAGQueryStatus.SUCCEEDED,
    )


def test_department_scope_contains_respects_unrestricted_and_explicit_membership() -> None:
    restricted = DepartmentScope(unrestricted=False, department_ids=frozenset({2, 7}))
    unrestricted = DepartmentScope(unrestricted=True, department_ids=frozenset())

    assert restricted.contains(2)
    assert not restricted.contains(3)
    assert unrestricted.contains(999)


@pytest.mark.asyncio
async def test_superuser_scope_is_unrestricted(tortoise_db) -> None:
    user = await create_user("root", is_superuser=True)

    scope = await DepartmentScopeService.for_user(user)

    assert scope == DepartmentScope(unrestricted=True, department_ids=frozenset())


@pytest.mark.asyncio
async def test_regular_user_scope_uses_only_explicit_active_department_links(tortoise_db) -> None:
    parent = await Dept.create(name="parent")
    child = await Dept.create(name="child", parent_id=parent.id)
    deleted = await Dept.create(name="deleted", is_deleted=True)
    user = await create_user("operator")
    await UserDepartment.create(user=user, dept=parent)
    await UserDepartment.create(user=user, dept=deleted)
    await DeptClosure.create(ancestor=parent.id, descendant=child.id, level=1)

    scope = await DepartmentScopeService.for_user(user)

    assert scope == DepartmentScope(unrestricted=False, department_ids=frozenset({parent.id}))
    assert not scope.contains(child.id)
    assert not scope.contains(deleted.id)


@pytest.mark.asyncio
async def test_regular_user_without_departments_has_empty_scope(tortoise_db) -> None:
    user = await create_user("unassigned")

    scope = await DepartmentScopeService.for_user(user)

    assert scope == DepartmentScope(unrestricted=False, department_ids=frozenset())


def test_require_department_rejects_out_of_scope_department() -> None:
    scope = DepartmentScope(unrestricted=False, department_ids=frozenset({2}))

    assert DepartmentScopeService.require_department(scope, 2) == 2
    with pytest.raises(HTTPException, match="Permission denied") as exc_info:
        DepartmentScopeService.require_department(scope, 3)

    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_knowledge_base_and_document_filters_use_department_intersection(tortoise_db) -> None:
    dept_two = await Dept.create(name="two")
    dept_three = await Dept.create(name="three")
    visible_kb = await KnowledgeBase.create(name="visible")
    shared_kb = await KnowledgeBase.create(name="shared")
    hidden_kb = await KnowledgeBase.create(name="hidden")
    await KnowledgeBaseDepartment.create(knowledge_base=visible_kb, dept=dept_two)
    await KnowledgeBaseDepartment.create(knowledge_base=shared_kb, dept=dept_two)
    await KnowledgeBaseDepartment.create(knowledge_base=shared_kb, dept=dept_three)
    await KnowledgeBaseDepartment.create(knowledge_base=hidden_kb, dept=dept_three)
    visible_doc = await create_document(visible_kb, dept_two, "visible.txt")
    hidden_doc = await create_document(visible_kb, dept_three, "hidden.txt")
    scope = DepartmentScope(unrestricted=False, department_ids=frozenset({dept_two.id}))

    knowledge_bases = await DepartmentScopeService.filter_knowledge_bases(KnowledgeBase.all(), scope)
    documents = await DepartmentScopeService.filter_documents(KnowledgeDocument.all(), scope)

    assert {item.id for item in knowledge_bases} == {visible_kb.id, shared_kb.id}
    assert [item.id for item in documents] == [visible_doc.id]
    assert hidden_doc.id not in {item.id for item in documents}


@pytest.mark.asyncio
async def test_empty_scope_filters_out_department_owned_data(tortoise_db) -> None:
    dept = await Dept.create(name="owned")
    knowledge_base = await KnowledgeBase.create(name="owned")
    await KnowledgeBaseDepartment.create(knowledge_base=knowledge_base, dept=dept)
    await create_document(knowledge_base, dept, "owned.txt")
    scope = DepartmentScope(unrestricted=False, department_ids=frozenset())

    assert await DepartmentScopeService.filter_knowledge_bases(KnowledgeBase.all(), scope) == []
    assert await DepartmentScopeService.filter_documents(KnowledgeDocument.all(), scope) == []


@pytest.mark.asyncio
async def test_unrestricted_scope_excludes_soft_deleted_knowledge_bases_and_documents(tortoise_db) -> None:
    dept = await Dept.create(name="all-active")
    active_kb = await KnowledgeBase.create(name="active")
    deleted_kb = await KnowledgeBase.create(name="deleted", is_deleted=True)
    await KnowledgeBaseDepartment.create(knowledge_base=active_kb, dept=dept)
    await KnowledgeBaseDepartment.create(knowledge_base=deleted_kb, dept=dept)
    active_document = await create_document(active_kb, dept, "active.txt")
    await create_document(active_kb, dept, "deleted.txt", is_deleted=True)
    await create_document(deleted_kb, dept, "deleted-parent.txt")
    scope = DepartmentScope(unrestricted=True, department_ids=frozenset())

    knowledge_bases = await DepartmentScopeService.filter_knowledge_bases(KnowledgeBase.all(), scope)
    documents = await DepartmentScopeService.filter_documents(KnowledgeDocument.all(), scope)

    assert [item.id for item in documents] == [active_document.id]
    assert [item.id for item in knowledge_bases] == [active_kb.id]


@pytest.mark.asyncio
async def test_restricted_scope_excludes_soft_deleted_knowledge_bases_and_documents(tortoise_db) -> None:
    dept = await Dept.create(name="scoped-active")
    active_kb = await KnowledgeBase.create(name="scoped-active")
    deleted_kb = await KnowledgeBase.create(name="scoped-deleted", is_deleted=True)
    await KnowledgeBaseDepartment.create(knowledge_base=active_kb, dept=dept)
    await KnowledgeBaseDepartment.create(knowledge_base=deleted_kb, dept=dept)
    active_document = await create_document(active_kb, dept, "scoped-active.txt")
    await create_document(active_kb, dept, "scoped-deleted.txt", is_deleted=True)
    await create_document(deleted_kb, dept, "scoped-deleted-parent.txt")
    scope = DepartmentScope(unrestricted=False, department_ids=frozenset({dept.id}))

    knowledge_bases = await DepartmentScopeService.filter_knowledge_bases(KnowledgeBase.all(), scope)
    documents = await DepartmentScopeService.filter_documents(KnowledgeDocument.all(), scope)

    assert [item.id for item in knowledge_bases] == [active_kb.id]
    assert [item.id for item in documents] == [active_document.id]


@pytest.mark.asyncio
async def test_query_log_filter_requires_entire_historical_snapshot_to_be_in_scope(tortoise_db) -> None:
    dept_two = await Dept.create(name="two")
    dept_three = await Dept.create(name="three")
    user = await create_user("auditor")
    only_two = await create_query_log(user, "only-two")
    two_and_three = await create_query_log(user, "two-and-three")
    only_three = await create_query_log(user, "only-three")
    empty_snapshot = await create_query_log(user, "empty")
    await RAGQueryLogDepartment.create(query_log=only_two, dept=dept_two)
    await RAGQueryLogDepartment.create(query_log=two_and_three, dept=dept_two)
    await RAGQueryLogDepartment.create(query_log=two_and_three, dept=dept_three)
    await RAGQueryLogDepartment.create(query_log=only_three, dept=dept_three)
    scope = DepartmentScope(unrestricted=False, department_ids=frozenset({dept_two.id}))

    logs = await DepartmentScopeService.filter_query_logs(RAGQueryLog.all(), scope)

    assert {item.id for item in logs} == {only_two.id, empty_snapshot.id}


@pytest.mark.asyncio
async def test_unrestricted_filters_return_all_rows(tortoise_db) -> None:
    dept = await Dept.create(name="all")
    user = await create_user("root", is_superuser=True)
    knowledge_base = await KnowledgeBase.create(name="all")
    await KnowledgeBaseDepartment.create(knowledge_base=knowledge_base, dept=dept)
    document = await create_document(knowledge_base, dept, "all.txt")
    log = await create_query_log(user, "all")
    await RAGQueryLogDepartment.create(query_log=log, dept=dept)
    scope = DepartmentScope(unrestricted=True, department_ids=frozenset())

    assert [item.id for item in await DepartmentScopeService.filter_knowledge_bases(KnowledgeBase.all(), scope)] == [
        knowledge_base.id
    ]
    assert [item.id for item in await DepartmentScopeService.filter_documents(KnowledgeDocument.all(), scope)] == [
        document.id
    ]
    assert [item.id for item in await DepartmentScopeService.filter_query_logs(RAGQueryLog.all(), scope)] == [log.id]
