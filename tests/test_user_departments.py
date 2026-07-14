from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import ValidationError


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
async def test_user_response_contains_department_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.controllers import user as user_module

    user = SimpleNamespace(
        to_dict=AsyncMock(return_value={"id": 9, "username": "operator"}),
        user_departments=SimpleNamespace(
            all=Mock(
                return_value=SimpleNamespace(
                    prefetch_related=AsyncMock(
                        return_value=[
                            SimpleNamespace(
                                dept_id=2, is_primary=True, dept=SimpleNamespace(name="Engineering")
                            ),
                            SimpleNamespace(
                                dept_id=7, is_primary=False, dept=SimpleNamespace(name="Support")
                            ),
                        ]
                    )
                )
            )
        ),
    )

    result = await user_module.user_controller.serialize_user(user)

    assert result["department_ids"] == [2, 7]
    assert result["primary_department_id"] == 2
    assert result["departments"] == [
        {"id": 2, "name": "Engineering", "is_primary": True},
        {"id": 7, "name": "Support", "is_primary": False},
    ]


def test_list_endpoint_filters_through_user_department_and_deduplicates() -> None:
    from pathlib import Path

    source = Path("app/api/v1/users/users.py").read_text(encoding="utf-8")

    assert "user_departments__dept_id=dept_id" in source
    assert ".distinct()" in source
    assert "Q(dept_id=dept_id)" not in source
    assert 'item.pop("dept_id"' not in source
