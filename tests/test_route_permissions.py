from dataclasses import dataclass

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.routing import APIRoute
from starlette.requests import Request

from app.controllers.api import ApiController
from app.core.dependency import PermissionControl
from app.models.admin import Api


class AwaitableList(list):
    def __await__(self):
        async def resolve():
            return self

        return resolve().__await__()


@dataclass(frozen=True)
class GrantedApi:
    method: str
    path: str


class Role:
    def __init__(self, apis):
        self.apis = AwaitableList(apis)


class User:
    is_superuser = False

    def __init__(self, apis):
        self.roles = AwaitableList([Role(apis)])


def make_request(method: str, path: str, *, path_format: str | None = None) -> Request:
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [],
        "scheme": "http",
        "server": ("testserver", 80),
        "client": ("testclient", 50000),
    }
    if path_format is not None:
        scope["route"] = type("Route", (), {"path_format": path_format})()
    return Request(scope)


@pytest.mark.asyncio
async def test_permission_matches_parameterized_route_template():
    template = "/api/v1/rag/knowledge-bases/{knowledge_base_id}"
    request = make_request("GET", "/api/v1/rag/knowledge-bases/42", path_format=template)

    await PermissionControl.has_permission(request, User([GrantedApi("GET", template)]))


@pytest.mark.asyncio
async def test_permission_rejects_wrong_http_method_for_route_template():
    template = "/api/v1/rag/knowledge-bases/{knowledge_base_id}"
    request = make_request("DELETE", "/api/v1/rag/knowledge-bases/42", path_format=template)

    with pytest.raises(HTTPException, match="Permission denied") as exc_info:
        await PermissionControl.has_permission(request, User([GrantedApi("GET", template)]))

    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "route",
    [None, object(), type("Route", (), {"path_format": None})(), type("Route", (), {"path_format": ""})()],
    ids=["missing-route", "missing-path-format", "none-path-format", "empty-path-format"],
)
async def test_permission_fails_closed_without_valid_route_template(route):
    request = make_request("GET", "/api/v1/health")
    if route is not None:
        request.scope["route"] = route

    with pytest.raises(HTTPException, match="Permission denied") as exc_info:
        await PermissionControl.has_permission(request, User([GrantedApi("GET", "/api/v1/health")]))

    assert exc_info.value.status_code == 403


def test_api_has_unique_method_path_constraint():
    assert Api._meta.unique_together == (("method", "path"),)


class ApiRecord:
    def __init__(self, repository, **values):
        self.repository = repository
        self.__dict__.update(values)

    def update_from_dict(self, values):
        self.__dict__.update(values)
        return self

    async def save(self):
        self.repository.writes.append(("update", self.method, self.path))


class ApiQuery:
    def __init__(self, repository, filters):
        self.repository = repository
        self.filters = filters

    def matching(self):
        return [
            row
            for row in self.repository.rows
            if all(getattr(row, name) == value for name, value in self.filters.items())
        ]

    async def first(self):
        return next(iter(self.matching()), None)

    async def delete(self):
        matches = self.matching()
        self.repository.rows = [row for row in self.repository.rows if row not in matches]
        self.repository.writes.extend(("delete", row.method, row.path) for row in matches)


class ApiRepository:
    def __init__(self):
        self.rows = [
            ApiRecord(self, method="GET", path="/obsolete", summary="obsolete", tags="old"),
        ]
        self.writes = []

    async def all(self):
        return list(self.rows)

    def filter(self, **filters):
        return ApiQuery(self, filters)

    async def create(self, **values):
        row = ApiRecord(self, **values)
        self.rows.append(row)
        self.writes.append(("create", row.method, row.path))
        return row


@pytest.mark.asyncio
async def test_api_refresh_is_idempotent_and_deterministic(monkeypatch):
    application = FastAPI()

    async def endpoint():
        return None

    application.router.routes.append(
        APIRoute(
            "/items/{item_id}",
            endpoint,
            methods={"POST", "GET"},
            dependencies=[Depends(lambda: None)],
            summary="Item",
            tags=["items"],
        )
    )
    repository = ApiRepository()
    monkeypatch.setattr("app.app", application)
    monkeypatch.setattr("app.controllers.api.Api", repository)

    controller = ApiController()
    await controller.refresh_api()
    first_rows = [(row.method, row.path, row.summary, row.tags) for row in repository.rows]
    first_writes = list(repository.writes)
    repository.writes.clear()

    await controller.refresh_api()
    second_rows = [(row.method, row.path, row.summary, row.tags) for row in repository.rows]

    assert first_rows == second_rows == [
        ("GET", "/items/{item_id}", "Item", "items"),
        ("POST", "/items/{item_id}", "Item", "items"),
    ]
    assert first_writes == [
        ("delete", "GET", "/obsolete"),
        ("create", "GET", "/items/{item_id}"),
        ("create", "POST", "/items/{item_id}"),
    ]
    assert repository.writes == [
        ("update", "GET", "/items/{item_id}"),
        ("update", "POST", "/items/{item_id}"),
    ]
