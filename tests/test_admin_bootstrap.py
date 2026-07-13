import argparse
import inspect
from unittest.mock import AsyncMock, Mock

import pytest
from tortoise.exceptions import IntegrityError


def test_validate_admin_input_rejects_short_password() -> None:
    from app.commands.create_admin import validate_admin_input

    with pytest.raises(ValueError, match="12 characters"):
        validate_admin_input("owner", "owner@example.com", "short")


@pytest.mark.parametrize("password", ["123456", "PASSWORD"])
def test_validate_admin_input_rejects_common_passwords_with_stable_message(password: str) -> None:
    from app.commands.create_admin import validate_admin_input

    with pytest.raises(ValueError, match="^Password is not allowed$"):
        validate_admin_input("owner", "owner@example.com", password)


def test_validate_admin_input_rejects_password_equal_to_long_username_case_insensitively() -> None:
    from app.commands.create_admin import validate_admin_input

    with pytest.raises(ValueError, match="^Password must not match username$"):
        validate_admin_input("LongAdminOwner", "owner@example.com", "lONGaDMINoWNER")


def test_validate_admin_input_rejects_invalid_email() -> None:
    from app.commands.create_admin import validate_admin_input

    with pytest.raises(ValueError, match="email"):
        validate_admin_input("owner", "owner.example.com", "correct-horse-42")


def test_validate_admin_input_accepts_strong_credentials() -> None:
    from app.commands.create_admin import validate_admin_input

    validate_admin_input("owner", "owner@example.com", "correct-horse-42")


@pytest.mark.asyncio
async def test_create_admin_initializes_hashes_and_creates_active_superuser(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.commands import create_admin as command

    init = AsyncMock()
    close_connections = AsyncMock()
    create = AsyncMock()
    password_hash = "$argon2id$test-hash"

    monkeypatch.setattr(command.Tortoise, "init", init)
    monkeypatch.setattr(command.Tortoise, "close_connections", close_connections)
    monkeypatch.setattr(command.User, "exists", AsyncMock(side_effect=[False, False]))
    monkeypatch.setattr(command.User, "create", create)
    hash_password = Mock(return_value=password_hash)
    monkeypatch.setattr(command, "get_password_hash", hash_password)

    await command.create_admin("owner", "owner@example.com", "correct-horse-42")

    init.assert_awaited_once_with(config=command.TORTOISE_ORM)
    assert command.User.exists.await_args_list[0].kwargs == {"username": "owner"}
    assert command.User.exists.await_args_list[1].kwargs == {"email": "owner@example.com"}
    hash_password.assert_called_once_with("correct-horse-42")
    create.assert_awaited_once_with(
        username="owner",
        email="owner@example.com",
        password=password_hash,
        is_active=True,
        is_superuser=True,
    )
    close_connections.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("existing_results", "message"),
    [([True], "username"), ([False, True], "email")],
)
async def test_create_admin_rejects_duplicates_and_closes_connections(
    monkeypatch: pytest.MonkeyPatch,
    existing_results: list[bool],
    message: str,
) -> None:
    from app.commands import create_admin as command

    monkeypatch.setattr(command.Tortoise, "init", AsyncMock())
    close_connections = AsyncMock()
    monkeypatch.setattr(command.Tortoise, "close_connections", close_connections)
    monkeypatch.setattr(command.User, "exists", AsyncMock(side_effect=existing_results))
    create = AsyncMock()
    monkeypatch.setattr(command.User, "create", create)

    with pytest.raises(ValueError, match=message):
        await command.create_admin("owner", "owner@example.com", "correct-horse-42")

    create.assert_not_awaited()
    close_connections.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_admin_translates_insert_race_and_closes_connections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.commands import create_admin as command

    monkeypatch.setattr(command.Tortoise, "init", AsyncMock())
    close_connections = AsyncMock()
    monkeypatch.setattr(command.Tortoise, "close_connections", close_connections)
    monkeypatch.setattr(command.User, "exists", AsyncMock(side_effect=[False, False]))
    monkeypatch.setattr(command.User, "create", AsyncMock(side_effect=IntegrityError("unique constraint")))

    with pytest.raises(ValueError, match="^Username or email already exists$"):
        await command.create_admin("owner", "owner@example.com", "correct-horse-42")

    close_connections.assert_awaited_once()


def test_cli_has_no_password_argument() -> None:
    from app.commands.create_admin import build_parser

    parser = build_parser()

    assert isinstance(parser, argparse.ArgumentParser)
    assert "password" not in {action.dest for action in parser._actions}


def test_cli_reads_password_twice_and_exits_on_mismatch_without_leaking_plaintext(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app.commands import create_admin as command

    passwords = iter(["correct-horse-42", "different-horse-42"])
    getpass = Mock(side_effect=lambda _prompt: next(passwords))
    monkeypatch.setattr(command.getpass, "getpass", getpass)

    with pytest.raises(SystemExit) as exc_info:
        command.main(["--username", "owner", "--email", "owner@example.com"])

    assert exc_info.value.code != 0
    assert getpass.call_count == 2
    output = capsys.readouterr()
    assert "correct-horse-42" not in output.out + output.err
    assert "different-horse-42" not in output.out + output.err


def test_cli_success_message_does_not_leak_password(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app.commands import create_admin as command

    plaintext = "correct-horse-42"
    monkeypatch.setattr(command.getpass, "getpass", Mock(side_effect=[plaintext, plaintext]))
    monkeypatch.setattr(command, "create_admin", AsyncMock())

    command.main(["--username", "owner", "--email", "owner@example.com"])

    output = capsys.readouterr()
    assert "created" in output.out.lower()
    assert plaintext not in output.out + output.err


def test_cli_reports_concurrent_duplicate_without_traceback_or_password(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from app.commands import create_admin as command

    plaintext = "correct-horse-42"
    monkeypatch.setattr(command.getpass, "getpass", Mock(side_effect=[plaintext, plaintext]))
    monkeypatch.setattr(
        command,
        "create_admin",
        AsyncMock(side_effect=ValueError("Username or email already exists")),
    )

    with pytest.raises(SystemExit) as exc_info:
        command.main(["--username", "owner", "--email", "owner@example.com"])

    output = capsys.readouterr()
    combined_output = output.out + output.err
    assert exc_info.value.code != 0
    assert "Username or email already exists" in combined_output
    assert "Traceback" not in combined_output
    assert plaintext not in combined_output


def test_startup_source_contains_no_automatic_superuser_initializer() -> None:
    from app.core import init_app

    source = inspect.getsource(init_app)

    assert "init_superuser" not in source
    assert "123456" not in source
