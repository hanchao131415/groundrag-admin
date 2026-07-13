from fastapi import FastAPI

from app import app


def test_app_is_fastapi_with_openapi_enabled():
    assert isinstance(app, FastAPI)
    assert app.openapi_url == "/openapi.json"
