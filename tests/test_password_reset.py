from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.exceptions import HTTPException
from pydantic import ValidationError


@pytest.mark.asyncio
async def test_reset_password_payload_is_required() -> None:
    from app.api.v1.users.users import reset_password

    with pytest.raises(TypeError):
        await reset_password()


@pytest.mark.parametrize(
    ("password", "confirmation"),
    [
        ("short", "short"),
        ("123456", "123456"),
        ("password", "password"),
        ("correct-horse-42", "different-horse-42"),
    ],
)
def test_reset_password_payload_rejects_invalid_passwords(password: str, confirmation: str) -> None:
    from app.schemas.users import ResetPassword

    with pytest.raises(ValidationError):
        ResetPassword(user_id=7, new_password=password, confirm_password=confirmation)


@pytest.mark.asyncio
async def test_reset_password_rejects_username_equivalent_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.controllers.user import user_controller
    from app.schemas.users import ResetPassword

    user = SimpleNamespace(username="LongAdminOwner", is_superuser=False, save=AsyncMock())
    monkeypatch.setattr(user_controller, "get", AsyncMock(return_value=user))

    with pytest.raises(HTTPException, match="must not match username"):
        await user_controller.reset_password(
            ResetPassword(
                user_id=7,
                new_password="lONGaDMINoWNER",
                confirm_password="lONGaDMINoWNER",
            )
        )

    user.save.assert_not_awaited()


@pytest.mark.asyncio
async def test_reset_password_hashes_strong_password_without_returning_plaintext(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.v1.users import users as users_api
    from app.controllers import user as user_module
    from app.schemas.users import ResetPassword

    plaintext = "correct-horse-42"
    password_hash = "$argon2id$test-hash"
    user = SimpleNamespace(username="operator", is_superuser=False, password="old-hash", save=AsyncMock())
    monkeypatch.setattr(user_module.user_controller, "get", AsyncMock(return_value=user))
    hash_password = Mock(return_value=password_hash)
    monkeypatch.setattr(user_module, "get_password_hash", hash_password)

    payload = ResetPassword(user_id=7, new_password=plaintext, confirm_password=plaintext)
    response = await users_api.reset_password(payload)

    hash_password.assert_called_once_with(password=plaintext)
    assert user.password == password_hash
    user.save.assert_awaited_once()
    assert plaintext not in response.body.decode()
    assert "123456" not in response.body.decode()


@pytest.mark.asyncio
async def test_reset_password_preserves_superuser_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.controllers.user import user_controller
    from app.schemas.users import ResetPassword

    user = SimpleNamespace(username="root", is_superuser=True, save=AsyncMock())
    monkeypatch.setattr(user_controller, "get", AsyncMock(return_value=user))
    payload = ResetPassword(
        user_id=1,
        new_password="correct-horse-42",
        confirm_password="correct-horse-42",
    )

    with pytest.raises(HTTPException) as exc_info:
        await user_controller.reset_password(payload)

    assert exc_info.value.status_code == 403
    user.save.assert_not_awaited()


def test_frontend_reset_requires_password_confirmation_and_never_discloses_default() -> None:
    user_view = Path(__file__).resolve().parents[1] / "web" / "src" / "views" / "system" / "user" / "index.vue"
    source = user_view.read_text(encoding="utf-8")

    assert "new_password" in source
    assert "confirm_password" in source
    assert "type=\"password\"" in source
    assert "123456" not in source
