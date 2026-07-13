from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from app import app


client = TestClient(app)


@pytest.mark.asyncio
async def test_database_readiness_executes_select_one(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api.v1 import health

    connection = AsyncMock()
    connection_get = Mock(return_value=connection)
    monkeypatch.setattr(health.connections, "get", connection_get)

    assert await health.database_ready() is True
    connection_get.assert_called_once_with("sqlite")
    connection.execute_query.assert_awaited_once_with("SELECT 1")


def test_liveness_returns_alive_without_database(monkeypatch: pytest.MonkeyPatch) -> None:
    database_get = AsyncMock(side_effect=AssertionError("liveness must not access the database"))
    monkeypatch.setattr("app.core.database.connections.get", database_get)

    response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "alive"
    database_get.assert_not_called()


def test_readiness_returns_ready_when_database_is_available(monkeypatch: pytest.MonkeyPatch) -> None:
    database_ready = AsyncMock(return_value=True)
    monkeypatch.setattr("app.api.v1.health.database_ready", database_ready)

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json()["data"]["database"] == "ready"
    database_ready.assert_awaited_once_with()


@pytest.mark.parametrize("probe_result", [False, RuntimeError("database details must stay private")])
def test_readiness_returns_unavailable_when_database_probe_fails(
    monkeypatch: pytest.MonkeyPatch, probe_result: bool | Exception
) -> None:
    if isinstance(probe_result, Exception):
        database_ready = AsyncMock(side_effect=probe_result)
    else:
        database_ready = AsyncMock(return_value=probe_result)
    monkeypatch.setattr("app.api.v1.health.database_ready", database_ready)

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json()["data"]["database"] == "unavailable"
    assert "details" not in response.text
