from contextlib import asynccontextmanager
import inspect
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError
from tortoise import Tortoise, connections


def user_create_payload(**overrides):
    payload = {
        "email": "operator@example.com",
        "username": "operator",
        "password": "correct-horse-42",
        "department_ids": [],
        "primary_department_id": None,
    }
    payload.update(overrides)
    return payload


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


async def seed_user_assignments():
    from app.models.admin import Dept, Role, User
    from app.models.rag import UserDepartment

    role_one = await Role.create(name="role-one")
    role_two = await Role.create(name="role-two")
    dept_one = await Dept.create(name="dept-one")
    dept_two = await Dept.create(name="dept-two")
    user = await User.create(
        username="operator",
        email="operator@example.com",
        password="$argon2id$existing-hash",
    )
    await user.roles.add(role_one)
    await UserDepartment.create(user=user, dept=dept_one, is_primary=True)
    return user, role_one, role_two, dept_one, dept_two


@pytest.mark.parametrize("schema_name", ["UserCreate", "UserUpdate"])
def test_user_payload_rejects_duplicate_departments(schema_name: str) -> None:
    from app.schemas import users

    schema = getattr(users, schema_name)
    payload = user_create_payload(department_ids=[3, 3])
    if schema_name == "UserUpdate":
        payload["id"] = 7
        payload.pop("password")

    with pytest.raises(ValidationError, match="duplicate"):
        schema(**payload)


@pytest.mark.parametrize("schema_name", ["UserCreate", "UserUpdate"])
def test_primary_department_must_be_in_department_ids(schema_name: str) -> None:
    from app.schemas import users

    schema = getattr(users, schema_name)
    payload = user_create_payload(department_ids=[3], primary_department_id=4)
    if schema_name == "UserUpdate":
        payload["id"] = 7
        payload.pop("password")

    with pytest.raises(ValidationError, match="primary"):
        schema(**payload)


@pytest.mark.parametrize("is_superuser", [False, True])
def test_empty_department_set_is_valid_for_all_users(is_superuser: bool) -> None:
    from app.schemas.users import UserCreate

    payload = UserCreate(**user_create_payload(is_superuser=is_superuser))

    assert payload.department_ids == []
    assert payload.primary_department_id is None


def test_create_dict_excludes_all_relationship_fields() -> None:
    from app.schemas.users import UserCreate

    payload = UserCreate(
        **user_create_payload(department_ids=[2], primary_department_id=2, role_ids=[5])
    )

    assert payload.create_dict().keys().isdisjoint(
        {"role_ids", "department_ids", "primary_department_id"}
    )
    assert "dept_id" not in type(payload).model_fields


@pytest.mark.asyncio
async def test_dict_update_excludes_identity_and_relationship_fields(tortoise_db) -> None:
    from app.controllers.user import user_controller

    user, role_one, _, dept_one, _ = await seed_user_assignments()

    updated = await user_controller.update(
        id=user.id,
        obj_in={
            "id": user.id + 100,
            "username": "renamed",
            "role_ids": [999],
            "department_ids": [999],
            "primary_department_id": 999,
        },
    )

    assert updated.id == user.id
    assert updated.username == "renamed"
    assert await updated.roles.all().values_list("id", flat=True) == [role_one.id]
    links = await updated.user_departments.all()
    assert [(link.dept_id, link.is_primary) for link in links] == [(dept_one.id, True)]


@pytest.mark.asyncio
async def test_replace_departments_validates_every_department_before_writing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.controllers import user as user_module

    query = SimpleNamespace(using_db=Mock(return_value=None))
    query.using_db.return_value = query
    query.all = AsyncMock(return_value=[SimpleNamespace(id=2, is_deleted=False)])
    dept_filter = Mock(return_value=query)
    monkeypatch.setattr(user_module.Dept, "filter", dept_filter)
    links_filter = Mock()
    monkeypatch.setattr(user_module.UserDepartment, "filter", links_filter)
    bulk_create = AsyncMock()
    monkeypatch.setattr(user_module.UserDepartment, "bulk_create", bulk_create)

    with pytest.raises(ValueError, match="department"):
        await user_module.user_controller.replace_departments(
            SimpleNamespace(id=9), [2, 7], 2, using_db=object()
        )

    links_filter.assert_not_called()
    bulk_create.assert_not_awaited()


@pytest.mark.asyncio
async def test_replace_departments_rejects_soft_deleted_department_without_writing(
    tortoise_db,
) -> None:
    from app.controllers.user import user_controller
    from app.models.rag import UserDepartment

    user, _, _, dept_one, dept_two = await seed_user_assignments()
    dept_two.is_deleted = True
    await dept_two.save()

    with pytest.raises(ValueError, match="deleted"):
        await user_controller.replace_departments(user, [dept_two.id], dept_two.id)

    links = await UserDepartment.filter(user_id=user.id).all()
    assert [(link.dept_id, link.is_primary) for link in links] == [(dept_one.id, True)]


@pytest.mark.asyncio
async def test_replace_departments_exactly_replaces_links_and_primary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.controllers import user as user_module

    connection = object()
    dept_query = SimpleNamespace(using_db=Mock(return_value=None))
    dept_query.using_db.return_value = dept_query
    dept_query.all = AsyncMock(
        return_value=[SimpleNamespace(id=2, is_deleted=False), SimpleNamespace(id=7, is_deleted=False)]
    )
    monkeypatch.setattr(user_module.Dept, "filter", Mock(return_value=dept_query))

    delete_query = SimpleNamespace(using_db=Mock(return_value=None))
    delete_query.using_db.return_value = delete_query
    delete_query.delete = AsyncMock()
    links_filter = Mock(return_value=delete_query)
    bulk_create = AsyncMock()
    link_model = Mock(side_effect=lambda **kwargs: SimpleNamespace(**kwargs))
    link_model.filter = links_filter
    link_model.bulk_create = bulk_create
    monkeypatch.setattr(user_module, "UserDepartment", link_model)

    await user_module.user_controller.replace_departments(
        SimpleNamespace(id=9), [2, 7], 7, using_db=connection
    )

    links_filter.assert_called_once_with(user_id=9)
    delete_query.using_db.assert_called_once_with(connection)
    delete_query.delete.assert_awaited_once()
    links = bulk_create.await_args.args[0]
    assert {(link.dept_id, link.is_primary) for link in links} == {(2, False), (7, True)}
    assert bulk_create.await_args.kwargs == {"using_db": connection}


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint_name", ["create_user", "update_user"])
async def test_user_writes_share_one_transaction(
    endpoint_name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api.v1.users import users as users_api
    from app.schemas.users import UserCreate, UserUpdate

    connection = object()

    @asynccontextmanager
    async def transaction():
        yield connection

    monkeypatch.setattr(users_api, "in_transaction", transaction)
    controller = users_api.user_controller
    monkeypatch.setattr(controller, "get_by_email", AsyncMock(return_value=None))
    user = SimpleNamespace(id=9)
    monkeypatch.setattr(controller, "create_user", AsyncMock(return_value=user))
    monkeypatch.setattr(controller, "update", AsyncMock(return_value=user))
    monkeypatch.setattr(controller, "update_roles", AsyncMock())
    monkeypatch.setattr(controller, "replace_departments", AsyncMock())

    if endpoint_name == "create_user":
        payload = UserCreate(
            **user_create_payload(department_ids=[2], primary_department_id=2, role_ids=[5])
        )
    else:
        payload = UserUpdate(
            id=9,
            email="operator@example.com",
            username="operator",
            department_ids=[2],
            primary_department_id=2,
            role_ids=[5],
        )

    await getattr(users_api, endpoint_name)(payload)

    write = controller.create_user if endpoint_name == "create_user" else controller.update
    assert write.await_args.kwargs["using_db"] is connection
    assert controller.update_roles.await_args.kwargs["using_db"] is connection
    assert controller.replace_departments.await_args.kwargs["using_db"] is connection


@pytest.mark.asyncio
async def test_failed_department_replacement_rolls_back_user_roles_and_departments(
    tortoise_db,
) -> None:
    from app.api.v1.users.users import update_user
    from app.models.admin import User
    from app.models.rag import UserDepartment
    from app.schemas.users import UserUpdate

    user, role_one, role_two, dept_one, _ = await seed_user_assignments()
    payload = UserUpdate(
        id=user.id,
        email=user.email,
        username="changed-first",
        role_ids=[role_two.id],
        department_ids=[999999],
        primary_department_id=999999,
    )

    with pytest.raises(ValueError, match="department"):
        await update_user(payload)

    stored = await User.get(id=user.id)
    assert stored.username == "operator"
    assert await stored.roles.all().values_list("id", flat=True) == [role_one.id]
    links = await UserDepartment.filter(user_id=user.id).all()
    assert [(link.dept_id, link.is_primary) for link in links] == [(dept_one.id, True)]


@pytest.mark.asyncio
async def test_update_exactly_replaces_roles_and_preserves_password_hash(tortoise_db) -> None:
    from app.api.v1.users.users import update_user
    from app.models.admin import User
    from app.schemas.users import UserUpdate

    user, _, role_two, dept_one, _ = await seed_user_assignments()
    original_hash = user.password
    payload = UserUpdate(
        id=user.id,
        email=user.email,
        username="renamed",
        role_ids=[role_two.id],
        department_ids=[dept_one.id],
        primary_department_id=dept_one.id,
    )

    await update_user(payload)

    stored = await User.get(id=user.id)
    assert stored.username == "renamed"
    assert stored.password == original_hash
    assert await stored.roles.all().values_list("id", flat=True) == [role_two.id]


@pytest.mark.asyncio
async def test_user_response_contains_department_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.controllers import user as user_module

    class PrefetchedRelation(list):
        _fetched = True

    roles = PrefetchedRelation()
    departments = PrefetchedRelation(
        [
            SimpleNamespace(dept_id=2, is_primary=True, dept=SimpleNamespace(name="Engineering")),
            SimpleNamespace(dept_id=7, is_primary=False, dept=SimpleNamespace(name="Support")),
        ]
    )
    user = SimpleNamespace(
        to_dict=AsyncMock(return_value={"id": 9, "username": "operator"}),
        roles=roles,
        user_departments=departments,
        fetch_related=AsyncMock(),
    )

    result = await user_module.user_controller.serialize_user(user)

    assert result["department_ids"] == [2, 7]
    assert result["primary_department_id"] == 2
    assert result["departments"] == [
        {"id": 2, "name": "Engineering", "is_primary": True},
        {"id": 7, "name": "Support", "is_primary": False},
    ]
    user.fetch_related.assert_not_awaited()


@pytest.mark.asyncio
async def test_list_user_prefetches_relationships_filters_and_deduplicates(
    tortoise_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api.v1.users.users import list_user
    from app.models.admin import Dept, Role, User
    from app.models.rag import UserDepartment

    role_one = await Role.create(name="role-one")
    role_two = await Role.create(name="role-two")
    dept_one = await Dept.create(name="dept-one")
    dept_two = await Dept.create(name="dept-two")
    first = await User.create(username="first", email="first@example.com", password="hash")
    second = await User.create(username="second", email="second@example.com", password="hash")
    third = await User.create(username="third", email="third@example.com", password="hash")
    await first.roles.add(role_one, role_two)
    await second.roles.add(role_two)
    await UserDepartment.create(user=first, dept=dept_one, is_primary=True)
    await UserDepartment.create(user=first, dept=dept_two, is_primary=False)
    await UserDepartment.create(user=second, dept=dept_one, is_primary=True)
    await UserDepartment.create(user=third, dept=dept_two, is_primary=True)

    connection = connections.get("sqlite")
    execute_query = AsyncMock(wraps=connection.execute_query)
    execute_query_dict = AsyncMock(wraps=connection.execute_query_dict)
    monkeypatch.setattr(connection, "execute_query", execute_query)
    monkeypatch.setattr(connection, "execute_query_dict", execute_query_dict)

    response = await list_user(
        page=1,
        page_size=100,
        username="",
        email="",
        dept_id=dept_one.id,
    )

    body = json.loads(response.body)
    assert body["total"] == 2
    assert [item["id"] for item in body["data"]] == [first.id, second.id]
    first_result = body["data"][0]
    assert first_result["department_ids"] == [dept_one.id, dept_two.id]
    assert first_result["primary_department_id"] == dept_one.id
    assert first_result["departments"] == [
        {"id": dept_one.id, "name": "dept-one", "is_primary": True},
        {"id": dept_two.id, "name": "dept-two", "is_primary": False},
    ]
    assert {role["id"] for role in first_result["roles"]} == {role_one.id, role_two.id}
    assert execute_query.await_count + execute_query_dict.await_count <= 6


def test_list_user_enforces_page_bounds() -> None:
    from app.api.v1.users.users import list_user

    parameters = inspect.signature(list_user).parameters
    page_constraints = parameters["page"].default.metadata
    page_size_constraints = parameters["page_size"].default.metadata

    assert any(getattr(constraint, "ge", None) == 1 for constraint in page_constraints)
    assert any(getattr(constraint, "ge", None) == 1 for constraint in page_size_constraints)
    assert any(getattr(constraint, "le", None) == 100 for constraint in page_size_constraints)
