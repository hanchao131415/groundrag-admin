from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import app
from app.settings import TORTOISE_ORM


def test_app_is_fastapi_with_openapi_enabled():
    assert isinstance(app, FastAPI)
    assert app.openapi_url == "/openapi.json"


def test_tests_use_in_memory_sqlite():
    sqlite_credentials = TORTOISE_ORM["connections"]["sqlite"]["credentials"]

    assert sqlite_credentials["file_path"] == ":memory:"

    with TestClient(app):
        pass
