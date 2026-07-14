from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from tortoise import Tortoise
from tortoise.exceptions import OperationalError

from app.core.dependency import AuthControl, PermissionControl
from app.core.init_app import register_exceptions
from app.models import Dept, KnowledgeBase, KnowledgeBaseDepartment, User, UserDepartment
from app.rag.api.knowledge import router as knowledge_router
from app.rag.schemas.knowledge import KnowledgeBaseCreate, KnowledgeBaseUpdate
from app.rag.services.knowledge import KnowledgeBaseService


@pytest.fixture
async def database() -> AsyncIterator[None]:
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


async def make_user(name: str, *departments: Dept, superuser: bool = False) -> User:
    user = await User.create(
        username=name,
        email=f"{name}@example.com",
        password="hash",
        is_superuser=superuser,
    )
    for department in departments:
        await UserDepartment.create(user=user, dept=department)
    return user


async def make_knowledge_base(name: str, *departments: Dept) -> KnowledgeBase:
    knowledge_base = await KnowledgeBase.create(name=name)
    for department in departments:
        await KnowledgeBaseDepartment.create(knowledge_base=knowledge_base, dept=department)
    return knowledge_base


def assert_not_found(exc_info: pytest.ExceptionInfo[HTTPException]) -> None:
    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "RESOURCE_NOT_FOUND"


def test_knowledge_base_input_validation() -> None:
    valid = KnowledgeBaseCreate(name="Knowledge", description=None, department_ids=[1, 2])
    assert valid.department_ids == [1, 2]

    invalid_payloads = [
        {"name": "", "department_ids": [1]},
        {"name": "x" * 101, "department_ids": [1]},
        {"name": "ok", "description": "x" * 1001, "department_ids": [1]},
        {"name": "ok", "department_ids": []},
        {"name": "ok", "department_ids": [1, 1]},
    ]
    for payload in invalid_payloads:
        with pytest.raises(ValidationError):
            KnowledgeBaseCreate.model_validate(payload)

    with pytest.raises(ValidationError):
        KnowledgeBaseUpdate(name="ok", department_ids=[])


@pytest.mark.asyncio
async def test_scoped_list_and_detail_only_return_intersecting_active_rows(database) -> None:
    visible_department = await Dept.create(name="visible")
    hidden_department = await Dept.create(name="hidden")
    user = await make_user("reader", visible_department)
    visible = await make_knowledge_base("visible", visible_department)
    shared = await make_knowledge_base("shared", visible_department, hidden_department)
    hidden = await make_knowledge_base("hidden", hidden_department)
    deleted = await make_knowledge_base("deleted", visible_department)
    deleted.is_deleted = True
    await deleted.save(update_fields=["is_deleted"])

    page = await KnowledgeBaseService.list(user, page=1, page_size=20)

    assert page.total == 2
    assert [item.id for item in page.items] == [shared.id, visible.id]
    assert (await KnowledgeBaseService.detail(user, shared.id)).department_ids == [visible_department.id]
    assert {item.id: item.department_ids for item in page.items} == {
        shared.id: [visible_department.id],
        visible.id: [visible_department.id],
    }
    for knowledge_base_id in (hidden.id, deleted.id, 999999):
        with pytest.raises(HTTPException) as exc_info:
            await KnowledgeBaseService.detail(user, knowledge_base_id)
        assert_not_found(exc_info)


@pytest.mark.asyncio
async def test_create_requires_every_department_in_scope_and_existing(database) -> None:
    managed = await Dept.create(name="managed")
    unmanaged = await Dept.create(name="unmanaged")
    deleted = await Dept.create(name="deleted", is_deleted=True)
    user = await make_user("creator", managed)

    created = await KnowledgeBaseService.create(
        user,
        KnowledgeBaseCreate(name="created", description="desc", department_ids=[managed.id]),
    )

    assert created.name == "created"
    assert created.department_ids == [managed.id]
    for department_ids in ([managed.id, unmanaged.id], [managed.id, deleted.id], [managed.id, 999999]):
        with pytest.raises(HTTPException) as exc_info:
            await KnowledgeBaseService.create(
                user,
                KnowledgeBaseCreate(name="forbidden", department_ids=department_ids),
            )
        assert_not_found(exc_info)
    assert await KnowledgeBase.filter(name="forbidden").count() == 0


@pytest.mark.asyncio
async def test_update_requires_all_existing_and_replacement_departments(database) -> None:
    managed = await Dept.create(name="managed")
    new_managed = await Dept.create(name="new-managed")
    unmanaged = await Dept.create(name="unmanaged")
    fully_authorized = await make_user("manager", managed, new_managed)
    partial = await make_user("partial", managed)
    mixed = await make_knowledge_base("mixed", managed, unmanaged)
    replaceable = await make_knowledge_base("replaceable", managed)

    for actor, knowledge_base, replacement in (
        (partial, mixed, [managed.id]),
        (partial, replaceable, [managed.id, new_managed.id]),
    ):
        with pytest.raises(HTTPException) as exc_info:
            await KnowledgeBaseService.update(
                actor,
                knowledge_base.id,
                KnowledgeBaseUpdate(name="changed", department_ids=replacement),
            )
        assert_not_found(exc_info)

    unchanged = await KnowledgeBaseService.detail(partial, replaceable.id)
    assert unchanged.name == "replaceable"
    assert unchanged.department_ids == [managed.id]

    updated = await KnowledgeBaseService.update(
        fully_authorized,
        replaceable.id,
        KnowledgeBaseUpdate(name="changed", description="new", department_ids=[new_managed.id]),
    )
    assert updated.name == "changed"
    assert updated.department_ids == [new_managed.id]


@pytest.mark.asyncio
async def test_restricted_user_cannot_update_or_delete_orphan_knowledge_base(database) -> None:
    department = await Dept.create(name="orphan-scope")
    user = await make_user("orphan-user", department)
    root = await make_user("orphan-root", superuser=True)
    orphan = await KnowledgeBase.create(name="orphan")

    with pytest.raises(HTTPException) as update_exc:
        await KnowledgeBaseService.update(
            user,
            orphan.id,
            KnowledgeBaseUpdate(name="claimed", department_ids=[department.id]),
        )
    assert_not_found(update_exc)

    with pytest.raises(HTTPException) as delete_exc:
        await KnowledgeBaseService.delete(user, orphan.id)
    assert_not_found(delete_exc)

    await KnowledgeBaseService.delete(root, orphan.id)
    assert (await KnowledgeBase.get(id=orphan.id)).is_deleted


@pytest.mark.asyncio
async def test_update_validates_replacement_before_deleting_links(database) -> None:
    managed = await Dept.create(name="managed")
    user = await make_user("rollback", managed)
    knowledge_base = await make_knowledge_base("stable", managed)

    with pytest.raises(HTTPException) as exc_info:
        await KnowledgeBaseService.update(
            user,
            knowledge_base.id,
            KnowledgeBaseUpdate(name="broken", department_ids=[managed.id, 999999]),
        )
    assert_not_found(exc_info)

    persisted = await KnowledgeBase.get(id=knowledge_base.id)
    assert persisted.name == "stable"
    assert await KnowledgeBaseDepartment.filter(knowledge_base_id=knowledge_base.id).values_list(
        "dept_id", flat=True
    ) == [managed.id]


@pytest.mark.asyncio
async def test_soft_delete_requires_all_existing_departments_and_is_idempotent(database) -> None:
    managed = await Dept.create(name="managed")
    unmanaged = await Dept.create(name="unmanaged")
    partial = await make_user("deleter", managed)
    root = await make_user("root", superuser=True)
    knowledge_base = await make_knowledge_base("shared", managed, unmanaged)

    with pytest.raises(HTTPException) as exc_info:
        await KnowledgeBaseService.delete(partial, knowledge_base.id)
    assert_not_found(exc_info)

    await KnowledgeBaseService.delete(root, knowledge_base.id)
    first = await KnowledgeBase.get(id=knowledge_base.id)
    assert first.is_deleted
    assert first.deleted_by_id == root.id
    assert first.deleted_at is not None

    await KnowledgeBaseService.delete(root, knowledge_base.id)
    second = await KnowledgeBase.get(id=knowledge_base.id)
    assert second.deleted_at == first.deleted_at
    assert second.deleted_by_id == root.id


@pytest.mark.asyncio
async def test_deleted_knowledge_base_still_checks_old_department_scope(database) -> None:
    managed = await Dept.create(name="deleted-managed")
    outsider_department = await Dept.create(name="deleted-outsider")
    owner = await make_user("deleted-owner", managed)
    outsider = await make_user("deleted-outsider", outsider_department)
    knowledge_base = await make_knowledge_base("already-deleted", managed)

    await KnowledgeBaseService.delete(owner, knowledge_base.id)

    with pytest.raises(HTTPException) as exc_info:
        await KnowledgeBaseService.delete(outsider, knowledge_base.id)
    assert_not_found(exc_info)

    await KnowledgeBaseService.delete(owner, knowledge_base.id)


@pytest.mark.asyncio
async def test_update_rolls_back_fields_and_links_when_new_link_insert_fails(database, monkeypatch) -> None:
    old_department = await Dept.create(name="rollback-old")
    new_department = await Dept.create(name="rollback-new")
    user = await make_user("rollback-write", old_department, new_department)
    knowledge_base = await make_knowledge_base("original", old_department)

    async def fail_link_insert(*args, **kwargs):
        raise OperationalError("injected link insert failure")

    monkeypatch.setattr(KnowledgeBaseDepartment, "bulk_create", fail_link_insert)

    with pytest.raises(HTTPException) as exc_info:
        await KnowledgeBaseService.update(
            user,
            knowledge_base.id,
            KnowledgeBaseUpdate(
                name="must-roll-back",
                description="must-roll-back",
                department_ids=[new_department.id],
            ),
        )

    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == "DATABASE_ERROR"
    persisted = await KnowledgeBase.get(id=knowledge_base.id)
    assert persisted.name == "original"
    assert persisted.description is None
    assert await KnowledgeBaseDepartment.filter(knowledge_base_id=knowledge_base.id).values_list(
        "dept_id", flat=True
    ) == [old_department.id]


@pytest.mark.asyncio
async def test_create_rolls_back_parent_when_link_insert_fails(database, monkeypatch) -> None:
    department = await Dept.create(name="create-rollback")
    user = await make_user("create-rollback-user", department)

    async def fail_link_insert(*args, **kwargs):
        raise OperationalError("injected link insert failure")

    monkeypatch.setattr(KnowledgeBaseDepartment, "bulk_create", fail_link_insert)

    with pytest.raises(HTTPException) as exc_info:
        await KnowledgeBaseService.create(
            user,
            KnowledgeBaseCreate(name="must-not-exist", department_ids=[department.id]),
        )

    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == "DATABASE_ERROR"
    assert not await KnowledgeBase.filter(name="must-not-exist").exists()


@pytest.mark.asyncio
async def test_list_paginates_with_stable_metadata_and_offset(database) -> None:
    department = await Dept.create(name="pagination")
    user = await make_user("pagination-user", department)
    knowledge_bases = [
        await make_knowledge_base(f"page-{index}", department)
        for index in range(5)
    ]

    page = await KnowledgeBaseService.list(user, page=2, page_size=2)

    assert [item.id for item in page.items] == [knowledge_bases[2].id, knowledge_bases[1].id]
    assert page.total == 5
    assert page.page == 2
    assert page.page_size == 2


@pytest.mark.asyncio
async def test_list_loads_department_links_in_constant_queries(database, monkeypatch) -> None:
    department = await Dept.create(name="query-count")
    user = await make_user("query-user", department)
    for index in range(8):
        await make_knowledge_base(f"query-{index}", department)

    connection = Tortoise.get_connection("sqlite")
    original_execute_query = connection.execute_query
    query_count = 0

    async def count_query(*args, **kwargs):
        nonlocal query_count
        query_count += 1
        return await original_execute_query(*args, **kwargs)

    monkeypatch.setattr(connection, "execute_query", count_query)

    page = await KnowledgeBaseService.list(user, page=1, page_size=8)

    assert len(page.items) == 8
    assert query_count <= 4


@pytest.mark.asyncio
async def test_superuser_reads_all_shared_department_relationships(database) -> None:
    first = await Dept.create(name="read-all-first")
    second = await Dept.create(name="read-all-second")
    root = await make_user("read-all-root", superuser=True)
    shared = await make_knowledge_base("read-all-shared", first, second)

    detail = await KnowledgeBaseService.detail(root, shared.id)
    page = await KnowledgeBaseService.list(root, page=1, page_size=20)

    assert detail.department_ids == [first.id, second.id]
    assert page.items[0].department_ids == [first.id, second.id]


@pytest.mark.asyncio
async def test_update_rolls_back_when_response_relationship_read_fails(database, monkeypatch) -> None:
    old_department = await Dept.create(name="response-old")
    new_department = await Dept.create(name="response-new")
    user = await make_user("response-user", old_department, new_department)
    knowledge_base = await make_knowledge_base("response-original", old_department)

    async def fail_serialize(*args, **kwargs):
        raise OperationalError("response relationship read failed")

    monkeypatch.setattr(KnowledgeBaseService, "_serialize", fail_serialize)

    with pytest.raises(HTTPException) as exc_info:
        await KnowledgeBaseService.update(
            user,
            knowledge_base.id,
            KnowledgeBaseUpdate(name="response-changed", department_ids=[new_department.id]),
        )

    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == "DATABASE_ERROR"
    persisted = await KnowledgeBase.get(id=knowledge_base.id)
    assert persisted.name == "response-original"
    assert await KnowledgeBaseDepartment.filter(knowledge_base_id=knowledge_base.id).values_list(
        "dept_id", flat=True
    ) == [old_department.id]


@pytest.mark.asyncio
async def test_create_rolls_back_when_response_relationship_read_fails(database, monkeypatch) -> None:
    department = await Dept.create(name="create-response")
    user = await make_user("create-response", department)

    async def fail_serialize(*args, **kwargs):
        raise OperationalError("response relationship read failed")

    monkeypatch.setattr(KnowledgeBaseService, "_serialize", fail_serialize)

    with pytest.raises(HTTPException) as exc_info:
        await KnowledgeBaseService.create(
            user,
            KnowledgeBaseCreate(name="create-response-fail", department_ids=[department.id]),
        )

    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == "DATABASE_ERROR"
    assert not await KnowledgeBase.filter(name="create-response-fail").exists()


@pytest.mark.asyncio
async def test_superuser_can_manage_any_active_department(database) -> None:
    first = await Dept.create(name="first")
    second = await Dept.create(name="second")
    root = await make_user("super", superuser=True)

    created = await KnowledgeBaseService.create(
        root, KnowledgeBaseCreate(name="all", department_ids=[first.id, second.id])
    )
    assert created.department_ids == [first.id, second.id]
    assert (await KnowledgeBaseService.list(root, page=1, page_size=10)).total == 1


@pytest.mark.asyncio
async def test_database_errors_have_a_stable_service_error(database, monkeypatch) -> None:
    root = await make_user("database-error", superuser=True)

    async def fail_scope(_user: User):
        raise OperationalError("internal database detail")

    monkeypatch.setattr("app.rag.services.knowledge.DepartmentScopeService.for_user", fail_scope)

    with pytest.raises(HTTPException) as exc_info:
        await KnowledgeBaseService.list(root, page=1, page_size=20)

    assert exc_info.value.status_code == 500
    assert exc_info.value.detail == "DATABASE_ERROR"


def build_api(user: User, *, grant_permission: bool) -> FastAPI:
    application = FastAPI()
    register_exceptions(application)
    application.include_router(
        knowledge_router,
        prefix="/api/v1/rag/knowledge-bases",
        dependencies=[],
    )

    async def current_user() -> User:
        return user

    async def permission() -> None:
        if not grant_permission:
            raise HTTPException(status_code=403, detail="FUNCTION_PERMISSION_DENIED")

    application.dependency_overrides[AuthControl.is_authed] = current_user
    application.dependency_overrides[PermissionControl.has_permission] = permission
    return application


@pytest.mark.asyncio
async def test_api_distinguishes_functional_403_from_scope_404(database) -> None:
    visible = await Dept.create(name="api-visible")
    hidden = await Dept.create(name="api-hidden")
    user = await make_user("api-user", visible)
    hidden_kb = await make_knowledge_base("hidden", hidden)

    denied_transport = ASGITransport(app=build_api(user, grant_permission=False))
    async with AsyncClient(transport=denied_transport, base_url="http://test") as client:
        denied = await client.get(f"/api/v1/rag/knowledge-bases/{hidden_kb.id}")
    assert denied.status_code == 403
    assert denied.json()["msg"] == "FUNCTION_PERMISSION_DENIED"

    granted_transport = ASGITransport(app=build_api(user, grant_permission=True))
    async with AsyncClient(transport=granted_transport, base_url="http://test") as client:
        hidden_response = await client.get(f"/api/v1/rag/knowledge-bases/{hidden_kb.id}")
        invalid_page = await client.get("/api/v1/rag/knowledge-bases", params={"page": 0, "page_size": 101})
    assert hidden_response.status_code == 404
    assert hidden_response.json()["msg"] == "RESOURCE_NOT_FOUND"
    assert invalid_page.status_code == 422


def test_router_uses_permission_dependency_and_parameterized_templates() -> None:
    application = FastAPI()
    application.include_router(
        knowledge_router,
        prefix="/api/v1/rag/knowledge-bases",
    )
    routes = {
        (method, route.path): route
        for route in application.routes
        if hasattr(route, "methods")
        for method in route.methods
    }
    expected = {
        ("GET", "/api/v1/rag/knowledge-bases"),
        ("POST", "/api/v1/rag/knowledge-bases"),
        ("GET", "/api/v1/rag/knowledge-bases/{knowledge_base_id}"),
        ("PUT", "/api/v1/rag/knowledge-bases/{knowledge_base_id}"),
        ("DELETE", "/api/v1/rag/knowledge-bases/{knowledge_base_id}"),
    }
    assert expected <= routes.keys()
    for key in expected:
        dependency_calls = {dependency.call for dependency in routes[key].dependant.dependencies}
        assert PermissionControl.has_permission in dependency_calls
        assert AuthControl.is_authed in dependency_calls
