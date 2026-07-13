import os

from app.settings import settings


def test_test_database_path_overrides_hostile_preexisting_environment() -> None:
    assert os.environ["DATABASE_PATH"] == ":memory:"
    assert str(settings.DATABASE_PATH) == ":memory:"
